import Foundation
import ImageCaptureCore

// Official macOS ImageCaptureCore bridge for LocalLens.
// Commands:
//   locallens-ios-bridge status
//   locallens-ios-bridge list
//   locallens-ios-bridge download <item_id> <dest_dir> <save_as_filename>
//   locallens-ios-bridge delete <item_id_1> [<item_id_2> ...]

struct DeviceStatusJSON: Codable {
    let connected: Bool
    let name: String?
    let productKind: String?
    let serialNumber: String?
    let uuid: String?
    let lockedOrUntrusted: Bool
    let iCloudPhotosEnabled: Bool
    let batteryLevel: Int?
    let itemCount: Int
}

struct MediaItemJSON: Codable {
    let itemId: String
    let name: String
    let folder: String
    let sizeBytes: Int64
    let createdAtISO: String?
    let uti: String
    let width: Int
    let height: Int
    let durationSeconds: Double
}

final class BridgeController: NSObject, ICDeviceBrowserDelegate, ICCameraDeviceDelegate, ICCameraDeviceDownloadDelegate {
    private let browser = ICDeviceBrowser()
    private var targetCamera: ICCameraDevice?
    private var sessionReady = false
    private var catalogReady = false
    private var downloadDone = false
    private var downloadError: String?

    func discoverCamera(waitCatalog: Bool, timeoutSeconds: TimeInterval) -> ICCameraDevice? {
        browser.delegate = self
        browser.browsedDeviceTypeMask = ICDeviceTypeMask(
            rawValue: ICDeviceTypeMask.camera.rawValue | ICDeviceLocationTypeMask.local.rawValue
        ) ?? .camera
        browser.start()

        let deadline = Date().addingTimeInterval(timeoutSeconds)
        while Date() < deadline {
            RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.08))
            if let cam = targetCamera {
                if cam.isAccessRestrictedAppleDevice && !waitCatalog {
                    break
                }
                if sessionReady && (!waitCatalog || catalogReady) {
                    break
                }
            }
        }
        return targetCamera
    }

    func stop() {
        targetCamera?.requestCloseSession()
        browser.stop()
    }

    // MARK: - ICDeviceBrowserDelegate
    func deviceBrowser(_ browser: ICDeviceBrowser, didAdd device: ICDevice, moreComing: Bool) {
        guard targetCamera == nil, let camera = device as? ICCameraDevice else { return }
        targetCamera = camera
        camera.delegate = self
        camera.requestOpenSession()
    }

    func deviceBrowser(_ browser: ICDeviceBrowser, didRemove device: ICDevice, moreGoing: Bool) {}

    // MARK: - ICCameraDeviceDelegate
    func device(_ device: ICDevice, didOpenSessionWithError error: (any Error)?) {
        sessionReady = (error == nil)
        if let cam = device as? ICCameraDevice, cam.contentCatalogPercentCompleted >= 100 {
            catalogReady = true
        }
    }

    func deviceDidBecomeReady(withCompleteContentCatalog device: ICCameraDevice) {
        sessionReady = true
        catalogReady = true
    }

    func didRemove(_ device: ICDevice) {}

    func device(_ device: ICDevice, didCloseSessionWithError error: (any Error)?) {}

    func cameraDevice(_ camera: ICCameraDevice, didAdd items: [ICCameraItem]) {}
    func cameraDevice(_ camera: ICCameraDevice, didRemove items: [ICCameraItem]) {}
    func cameraDevice(_ camera: ICCameraDevice, didRenameItems items: [ICCameraItem]) {}
    func cameraDevice(_ camera: ICCameraDevice, didCompleteDeleteFilesWithError error: (any Error)?) {}
    func cameraDeviceDidChangeCapability(_ camera: ICCameraDevice) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceiveThumbnail thumbnail: CGImage?, for item: ICCameraItem, error: (any Error)?) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceiveMetadata metadata: [AnyHashable: Any]?, for item: ICCameraItem, error: (any Error)?) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceivePTPEvent eventData: Data) {}
    func cameraDeviceDidRemoveAccessRestriction(_ device: ICDevice) {
        if let cam = device as? ICCameraDevice, cam.contentCatalogPercentCompleted >= 100 {
            catalogReady = true
        }
    }
    func cameraDeviceDidEnableAccessRestriction(_ device: ICDevice) {}

    // MARK: - Download
    func download(file: ICCameraFile, toDir: URL, saveAs: String, timeoutSeconds: TimeInterval) -> String? {
        guard let cam = targetCamera else { return "No camera connected" }
        downloadDone = false
        downloadError = nil
        let opts: [ICDownloadOption: Any] = [
            .downloadsDirectoryURL: toDir,
            .saveAsFilename: saveAs,
            .overwrite: false,
        ]
        cam.requestDownloadFile(
            file,
            options: opts,
            downloadDelegate: self,
            didDownloadSelector: #selector(didDownloadFile(_:error:options:contextInfo:)),
            contextInfo: nil
        )
        let deadline = Date().addingTimeInterval(timeoutSeconds)
        while !downloadDone && Date() < deadline {
            RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
        }
        if !downloadDone {
            return "USB download timed out"
        }
        return downloadError
    }

    @objc func didDownloadFile(
        _ file: ICCameraFile,
        error: (any Error)?,
        options: [String: Any] = [:],
        contextInfo: UnsafeMutableRawPointer?
    ) {
        if let err = error {
            downloadError = err.localizedDescription
        }
        downloadDone = true
    }
}

func makeItemId(_ file: ICCameraFile) -> String {
    let folder = file.parentFolder?.name ?? "DCIM"
    let name = file.name ?? "unknown"
    return "\(folder)/\(name):\(file.fileSize)"
}

func emitJSON<T: Encodable>(_ value: T) {
    let encoder = JSONEncoder()
    if let data = try? encoder.encode(value), let text = String(data: data, encoding: .utf8) {
        print(text)
    }
}

let args = CommandLine.arguments
let command = args.count > 1 ? args[1] : "status"
let controller = BridgeController()
defer { controller.stop() }

let isoFmt = ISO8601DateFormatter()

switch command {
case "status":
    guard let cam = controller.discoverCamera(waitCatalog: false, timeoutSeconds: 2.5) else {
        emitJSON(DeviceStatusJSON(
            connected: false, name: nil, productKind: nil, serialNumber: nil,
            uuid: nil, lockedOrUntrusted: false, iCloudPhotosEnabled: false,
            batteryLevel: nil, itemCount: 0
        ))
        exit(0)
    }
    let files = (cam.mediaFiles as? [ICCameraFile]) ?? []
    let batt = cam.batteryLevelAvailable ? Int(cam.batteryLevel) : nil
    emitJSON(DeviceStatusJSON(
        connected: true,
        name: cam.name,
        productKind: cam.productKind,
        serialNumber: cam.serialNumberString,
        uuid: cam.uuidString,
        lockedOrUntrusted: cam.isAccessRestrictedAppleDevice,
        iCloudPhotosEnabled: cam.iCloudPhotosEnabled,
        batteryLevel: batt,
        itemCount: files.count
    ))

case "list":
    guard let cam = controller.discoverCamera(waitCatalog: true, timeoutSeconds: 12.0) else {
        emitJSON([MediaItemJSON]())
        exit(0)
    }
    let files = (cam.mediaFiles as? [ICCameraFile]) ?? []
    let out: [MediaItemJSON] = files.map { f in
        let dt = f.creationDate ?? f.modificationDate
        return MediaItemJSON(
            itemId: makeItemId(f),
            name: f.name ?? "IMG_UNKNOWN",
            folder: f.parentFolder?.name ?? "DCIM",
            sizeBytes: Int64(f.fileSize),
            createdAtISO: dt.map { isoFmt.string(from: $0) },
            uti: f.uti ?? "",
            width: f.width,
            height: f.height,
            durationSeconds: f.duration
        )
    }
    emitJSON(out)

case "download":
    guard args.count >= 5 else {
        fputs("Usage: download <item_id> <dest_dir> <save_as>\n", stderr)
        exit(2)
    }
    let targetId = args[2]
    let destDir = URL(fileURLWithPath: args[3], isDirectory: true)
    let saveAs = args[4]
    guard let cam = controller.discoverCamera(waitCatalog: true, timeoutSeconds: 12.0) else {
        fputs("No iPhone connected over USB\n", stderr)
        exit(1)
    }
    let files = (cam.mediaFiles as? [ICCameraFile]) ?? []
    guard let match = files.first(where: { makeItemId($0) == targetId }) else {
        fputs("Item not found on iPhone: \(targetId)\n", stderr)
        exit(1)
    }
    if let err = controller.download(file: match, toDir: destDir, saveAs: saveAs, timeoutSeconds: 300.0) {
        fputs("Download failed: \(err)\n", stderr)
        exit(1)
    }
    print("{\"ok\":true}")

case "delete":
    guard args.count >= 3 else {
        fputs("Usage: delete <item_id_1> [...]\n", stderr)
        exit(2)
    }
    let wanted = Set(args.dropFirst(2))
    guard let cam = controller.discoverCamera(waitCatalog: true, timeoutSeconds: 12.0) else {
        fputs("No iPhone connected over USB\n", stderr)
        exit(1)
    }
    let files = (cam.mediaFiles as? [ICCameraFile]) ?? []
    let targets = files.filter { f in
        let fullId = makeItemId(f)
        let nameKey = "\(f.name ?? ""):\(f.fileSize)"
        let bareName = f.name ?? ""
        return wanted.contains(fullId) || wanted.contains(nameKey) || wanted.contains(bareName)
    }
    if targets.isEmpty {
        print("{\"deleted\":0,\"failed\":0}")
        exit(0)
    }
    var done = false
    var failedCount = 0
    cam.requestDeleteFiles(
        targets,
        deleteFailed: { failedDict in
            failedCount += failedDict.count
        },
        completion: { _, _ in
            done = true
        }
    )
    let deadline = Date().addingTimeInterval(120.0)
    while !done && Date() < deadline {
        RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
    }
    let deletedCount = max(0, targets.count - failedCount)
    print("{\"deleted\":\(deletedCount),\"failed\":\(failedCount)}")

default:
    fputs("Unknown command: \(command)\n", stderr)
    exit(2)
}
