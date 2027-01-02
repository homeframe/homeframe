#if os(iOS)
import UIKit
import UniformTypeIdentifiers

/// A photo handed over by another app or by iOS's picker, as the JPEG that is sent.
enum PhotoItem {
    static func isPhoto(_ provider: NSItemProvider) -> Bool {
        provider.hasItemConformingToTypeIdentifier(UTType.image.identifier)
    }

    /// Read from its file where there is one (a full photo never fits in the
    /// share extension's memory), else from what the other app gives: a
    /// screenshot's markup hands over the picture itself.
    static func jpeg(from provider: NSItemProvider) async -> Data? {
        let image = UTType.image.identifier
        let fromFile: Data? = await withCheckedContinuation { done in
            provider.loadFileRepresentation(forTypeIdentifier: image) { url, _ in
                // The file is gone when this returns: made small here.
                done.resume(returning: url.flatMap(PhotoPrep.jpeg(at:)))
            }
        }
        if let fromFile { return fromFile }
        switch try? await provider.loadItem(forTypeIdentifier: image) {
        case let url as URL: return PhotoPrep.jpeg(at: url)
        case let data as Data: return PhotoPrep.jpeg(data)
        case let picture as UIImage: return jpeg(image: picture)
        default: return nil
        }
    }

    static func jpeg(image: UIImage) -> Data? {
        image.jpegData(compressionQuality: 0.95).flatMap(PhotoPrep.jpeg(_:))
    }
}
#endif
