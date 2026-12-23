import XCTest
@testable import Homeframe

/// A shared YouTube link goes to the server's "Send to a screen" page (Shared/YouTubeShare.swift).
final class YouTubeShareTests: XCTestCase {
    func testAYouTubeLinkInSharedWordsIsFound() {
        XCTAssertEqual(YouTubeShare.link(in: "Look! https://youtu.be/dQw4w9WgXcQ?si=x."), "https://youtu.be/dQw4w9WgXcQ?si=x")
        XCTAssertEqual(YouTubeShare.link(in: "https://music.youtube.com/playlist?list=PLx"), "https://music.youtube.com/playlist?list=PLx")
        XCTAssertEqual(YouTubeShare.link(in: "www.youtube.com/shorts/dQw4w9WgXcQ"), "www.youtube.com/shorts/dQw4w9WgXcQ")
    }

    func testOtherWordsAreNotALink() {
        XCTAssertNil(YouTubeShare.link(in: "https://example.com/watch?v=dQw4w9WgXcQ"))
        XCTAssertNil(YouTubeShare.link(in: "school flyer: pick up at 3"))
        XCTAssertNil(YouTubeShare.link(in: nil))
    }

    func testTheSendPageCarriesTheWordsAndTheKey() throws {
        let url = try XCTUnwrap(YouTubeShare.sendURL(server: "http://homeframe.test:8080/", text: "Look https://youtu.be/x?a=1&b=2+3", token: "k+y"))
        let parts = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false))
        XCTAssertEqual(parts.path, "/send")
        XCTAssertEqual(parts.queryItems?.first { $0.name == "text" }?.value, "Look https://youtu.be/x?a=1&b=2+3")
        XCTAssertEqual(parts.queryItems?.first { $0.name == "token" }?.value, "k+y")
        XCTAssertFalse(url.absoluteString.contains("+"))
    }

    func testTheSheetOffersEachScreenAndWaitingInLineWhereOnePlays() {
        let status: [String: Any] = ["on": true, "screens": [
            ["id": "kitchen", "name": "Kitchen"], ["id": "den", "name": "Den", "playing": true], ["name": "no id"]]]
        let video = "https://youtu.be/dQw4w9WgXcQ"
        XCTAssertEqual(YouTubeShare.choices(status: status, link: video), [
            .init(screen: "kitchen", name: "Kitchen", mode: .play),
            .init(screen: "den", name: "Den", mode: .play),
            .init(screen: "den", name: "Den", mode: .next),
            .init(screen: "den", name: "Den", mode: .last),
        ])
        // A playlist always plays at once; off or unread: the page instead.
        XCTAssertEqual(YouTubeShare.choices(status: status, link: "https://youtube.com/playlist?list=PLx").count, 2)
        XCTAssertEqual(YouTubeShare.choices(status: nil, link: video), [])
        XCTAssertEqual(YouTubeShare.choices(status: ["on": false, "screens": [["id": "a"]]], link: video), [])
    }

    func testAChoiceSendsToPlayOrToTheQueue() {
        let video = "https://youtu.be/x"
        let play = YouTubeShare.request(.init(screen: "den", name: "Den", mode: .play), link: video)
        XCTAssertEqual(play.path, "/api/media/youtube/play")
        XCTAssertEqual(play.body["screen"] as? String, "den")
        XCTAssertNil(play.body["last"])
        let last = YouTubeShare.request(.init(screen: "den", name: "Den", mode: .last), link: video)
        XCTAssertEqual(last.path, "/api/media/youtube/queue")
        XCTAssertEqual(last.body["last"] as? Bool, true)
        XCTAssertEqual(YouTubeShare.statusURL(server: "http://homeframe.test:8080/")?.absoluteString,
                       "http://homeframe.test:8080/api/media/youtube")
    }
}
