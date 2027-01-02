import ImageIO
import UniformTypeIdentifiers
import XCTest
@testable import Homeframe

/// Send a photo (#400): what is sent, where it may go, and what came of it.
@MainActor
final class SendPhotoTests: XCTestCase {
    /// A picture of this size with a place and a time in it, as a phone's camera writes one.
    private func photo(_ width: Int, _ height: Int, orientation: Int = 1) throws -> Data {
        let context = try XCTUnwrap(CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.setFillColor(CGColor(red: 0.2, green: 0.4, blue: 0.8, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        let out = NSMutableData()
        let writer = try XCTUnwrap(CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil))
        CGImageDestinationAddImage(writer, try XCTUnwrap(context.makeImage()), [
            kCGImagePropertyOrientation: orientation,
            kCGImagePropertyGPSDictionary: [kCGImagePropertyGPSLatitude: 1.5, kCGImagePropertyGPSLatitudeRef: "N"],
            kCGImagePropertyExifDictionary: [kCGImagePropertyExifDateTimeOriginal: "2026:01:02 03:04:05"],
        ] as CFDictionary)
        XCTAssertTrue(CGImageDestinationFinalize(writer))
        return out as Data
    }

    private func properties(_ data: Data) throws -> [CFString: Any] {
        let source = try XCTUnwrap(CGImageSourceCreateWithData(data as CFData, nil))
        return try XCTUnwrap(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any])
    }

    func testThePhotoIsMadeSmallUprightAndSaysNothingOfWhereItWasTaken() throws {
        let taken = try photo(4000, 3000, orientation: 6)
        XCTAssertNotNil(try properties(taken)[kCGImagePropertyGPSDictionary], "the phone's own has its place")
        let sent = try properties(XCTUnwrap(PhotoPrep.jpeg(taken)))
        // Orientation 6 is a portrait held sideways: drawn upright.
        XCTAssertEqual(sent[kCGImagePropertyPixelWidth] as? Int, 1536)
        XCTAssertEqual(sent[kCGImagePropertyPixelHeight] as? Int, 2048)
        XCTAssertNil(sent[kCGImagePropertyGPSDictionary])
        XCTAssertNil((sent[kCGImagePropertyExifDictionary] as? [CFString: Any])?[kCGImagePropertyExifDateTimeOriginal])
        // A small one is not blown up, and what is no picture is nothing.
        XCTAssertEqual(try properties(XCTUnwrap(PhotoPrep.jpeg(photo(300, 200))))[kCGImagePropertyPixelWidth] as? Int, 300)
        XCTAssertNil(PhotoPrep.jpeg(Data("not a photo".utf8)))
    }

    func testWhereAPhotoMayGo() {
        let choices = PhotoChoices.from([
            "screens": [["id": "kitchen-wall", "name": "Kitchen wall", "room": "Kitchen", "online": true, "night": false],
                        ["id": "tv:den", "name": "Den TV", "online": false, "night": true], ["name": "no id"]],
            "photo_rooms": [["id": "kitchen", "name": "Kitchen", "night": false]],
            "show_seconds": ["short": 60, "long": 600]])
        XCTAssertEqual(choices.all.map(\.id), ["everywhere", "room:kitchen", "screen:kitchen-wall", "screen:tv:den"])
        XCTAssertEqual(choices.screens[1].night, true)
        XCTAssertEqual(choices.screens[1].online, false)
        // A house with no screen offers nothing, not "Everywhere".
        XCTAssertEqual(PhotoChoices.from([:]).all, [])
    }

    private func model(_ server: PersonalServer, hosts: [String] = ["http://192.0.2.10:8080"]) -> SendPhotoModel {
        SendPhotoModel { PersonalClient(bases: hosts, token: "key-1", send: server.send) }
    }

    private func offering() -> PersonalServer {
        let server = PersonalServer()
        server.quickAnswer = (200, ["screens": [["id": "kitchen-wall", "name": "Kitchen wall"]],
                                    "photo_rooms": [["id": "kitchen", "name": "Kitchen"]]])
        return server
    }

    func testAPhotoIsSentWithTheAppsKeyToWhereItWasPointed() async throws {
        let server = offering()
        server.shareAnswer = (200, ["ok": true, "shown": 1, "held": ["Bedside"]])
        let model = model(server)
        XCTAssertFalse(model.ready)
        await model.findPlaces()
        XCTAssertFalse(model.ready, "no photo yet")
        let jpeg = try XCTUnwrap(PhotoPrep.jpeg(photo(300, 200)))
        model.take(jpeg)
        model.target = PhotoTarget(kind: .room, id: "room:kitchen", name: "Kitchen")
        model.caption = "  Look  "
        XCTAssertTrue(model.ready)
        await model.send()
        let call = try XCTUnwrap(server.calls(to: "/api/agent/personal/share").first)
        XCTAssertEqual(call.headers["X-Panel-Token"], "key-1")
        XCTAssertTrue(call.headers["Content-Type"]?.hasPrefix("multipart/form-data; boundary=") ?? false)
        let form = String(decoding: call.raw, as: UTF8.self)
        for part in ["name=\"to\"\r\n\r\nshow\r\n", "name=\"target\"\r\n\r\nroom:kitchen\r\n",
                     "name=\"seconds\"\r\n\r\n60\r\n", "name=\"note\"\r\n\r\nLook\r\n"] {
            XCTAssertTrue(form.contains(part), part)
        }
        XCTAssertNotNil(call.raw.range(of: jpeg), "the picture itself, untouched")
        XCTAssertEqual(model.sent, .shown(1, held: ["Bedside"]))
        XCTAssertEqual(model.sent?.words, "On 1 screen. Not on Bedside: it’s night there.")
    }

    func testATryAgainIsTheSamePhotoAndASecondSendIsNot() async throws {
        let server = offering()
        let model = model(server)
        await model.findPlaces()
        model.take(try PhotoPrep.jpeg(photo(30, 20)))
        func lastId() -> String? {
            let form = String(decoding: server.calls(to: "/api/agent/personal/share").last?.raw ?? Data(), as: UTF8.self)
            return form.components(separatedBy: "name=\"client_id\"\r\n\r\n").dropFirst().first?
                .components(separatedBy: "\r\n").first
        }
        server.shareAnswer = (503, [:])
        await model.send()
        let first = lastId()
        XCTAssertEqual(model.sent, .refused(nil))
        server.shareAnswer = (200, ["ok": true, "shown": 2, "held": []])
        await model.send()
        XCTAssertEqual(lastId(), first, "the server shows one photo once")
        XCTAssertEqual(model.sent?.words, "On 2 screens.")
        await model.send()
        XCTAssertNotEqual(lastId(), first)
    }

    func testTheServersNoIsSaidInItsOwnWords() async throws {
        let server = offering()
        server.shareAnswer = (403, ["detail": "Guest access has ended."])
        let model = model(server)
        await model.findPlaces()
        model.take(try PhotoPrep.jpeg(photo(30, 20)))
        await model.send()
        XCTAssertEqual(model.sent?.words, "Guest access has ended.")
        XCTAssertEqual(model.sent?.ok, false)
    }

    func testAwayOrUnreadableSendsNothing() async {
        let server = offering()
        server.deadHosts = ["192.0.2.10"]
        let model = model(server)
        await model.findPlaces()
        XCTAssertEqual(model.places, .away)
        server.deadHosts = []
        await model.findPlaces()
        model.take(nil)
        XCTAssertTrue(model.unreadable)
        await model.send()
        XCTAssertTrue(server.calls(to: "/api/agent/personal/share").isEmpty)
        XCTAssertEqual(PersonalLink.of(URL(string: "homeframe://photo")!), .photo)
    }
}
