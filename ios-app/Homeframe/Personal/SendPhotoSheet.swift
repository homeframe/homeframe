import PhotosUI
import SwiftUI
import UIKit

/// Send a photo from someone's own app (#400): chosen from their photos or taken
/// now, then onto a screen (Shared/SendPhotoView.swift). The photo picker is
/// iOS's own, in its own process: the app is given the one photo picked and never
/// asks for the photo library. The camera is asked for when it is first used.
struct SendPhotoSheet: View {
    @StateObject private var model: SendPhotoModel
    private let close: () -> Void
    @State private var getting: Getting?

    private enum Getting: Identifiable {
        case library, camera
        var id: Self { self }
    }

    init(sync: PersonalSync, close: @escaping () -> Void) {
        _model = StateObject(wrappedValue: SendPhotoModel { [weak sync] in sync?.photoClient() })
        self.close = close
    }

    var body: some View {
        NavigationView {
            SendPhotoForm(model: model) {
                Button { getting = .library } label: {
                    Label(model.preview == nil ? SharedL10n.photoChoose : SharedL10n.photoChooseAnother,
                          systemImage: "photo.on.rectangle")
                }
                .accessibilityIdentifier("photo-choose")
                if UIImagePickerController.isSourceTypeAvailable(.camera) {
                    Button { getting = .camera } label: { Label(SharedL10n.photoTake, systemImage: "camera") }
                        .accessibilityIdentifier("photo-take")
                }
            }
            .navigationTitle(SharedL10n.photoTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L10n.settingsDone, action: close) }
                ToolbarItem(placement: .confirmationAction) { SendPhotoButton(model: model) }
            }
        }
        .navigationViewStyle(.stack)
        .fullScreenCover(item: $getting) { way in
            switch way {
            case .library: PhotoLibraryPicker(done: picked).ignoresSafeArea()
            case .camera: CameraPicker(done: picked).ignoresSafeArea()
            }
        }
    }

    /// Nil: nothing was chosen, and the photo before it stays.
    private func picked(_ result: PickedPhoto?) {
        getting = nil
        if let result { model.take(result.jpeg) }
    }
}

/// A photo that was chosen: its JPEG, or nil in it when it could not be read.
struct PickedPhoto {
    var jpeg: Data?
}

private struct PhotoLibraryPicker: UIViewControllerRepresentable {
    let done: (PickedPhoto?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(done) }

    func makeUIViewController(context: Context) -> PHPickerViewController {
        var config = PHPickerConfiguration()
        config.filter = .images
        config.selectionLimit = 1
        let picker = PHPickerViewController(configuration: config)
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: PHPickerViewController, context: Context) {}

    final class Coordinator: NSObject, PHPickerViewControllerDelegate {
        let done: (PickedPhoto?) -> Void
        init(_ done: @escaping (PickedPhoto?) -> Void) { self.done = done }

        func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
            guard let item = results.first?.itemProvider else { return done(nil) }
            Task { @MainActor in done(PickedPhoto(jpeg: await PhotoItem.jpeg(from: item))) }
        }
    }
}

private struct CameraPicker: UIViewControllerRepresentable {
    let done: (PickedPhoto?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(done) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: UIImagePickerController, context: Context) {}

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let done: (PickedPhoto?) -> Void
        init(_ done: @escaping (PickedPhoto?) -> Void) { self.done = done }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            let image = info[.originalImage] as? UIImage
            done(PickedPhoto(jpeg: image.flatMap(PhotoItem.jpeg(image:))))
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { done(nil) }
    }
}
