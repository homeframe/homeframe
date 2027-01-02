import XCTest
@testable import Homeframe

/// Share to the household inbox (#400): what is sent, what waits on the phone
/// when no server answers, and what is said.
@MainActor
final class InboxShareTests: XCTestCase {
    private let base = "http://192.0.2.10:8080"
    private let path = "/api/agent/personal/share"
    private let pdf = Data("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n".utf8)

    private func files(personal: Bool = true) -> SharedFiles {
        let files = scratchFiles()
        files.save(AppLink(personal: personal, lan: base))
        return files
    }

    private func outbox(_ server: PersonalServer, _ files: SharedFiles) -> Outbox {
        Outbox(files: files, token: { "key-1" }, send: server.send, upload: server.send)
    }

    private func flyer(_ data: Data? = nil, name: String = "School flyer.pdf") throws -> InboxShare.Item {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try (data ?? pdf).write(to: url)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }
        return .file(InboxShare.File(url: url, name: name, mime: "application/pdf"))
    }

    private func model(_ item: InboxShare.Item, _ server: PersonalServer, _ files: SharedFiles) -> InboxShareModel {
        let base = base
        return InboxShareModel(item: item, outbox: outbox(server, files)) {
            PersonalClient(bases: [base], token: "key-1", send: server.send)
        }
    }

    private func field(_ name: String, in raw: Data) -> String? {
        String(decoding: raw, as: UTF8.self).components(separatedBy: "name=\"\(name)\"\r\n\r\n")
            .dropFirst().first?.components(separatedBy: "\r\n").first
    }

    func testAPDFGoesToTheInboxWithItsNameItsNoteAndTheAppsKey() async throws {
        let server = PersonalServer(), files = files()
        server.shareAnswer = (200, ["ok": true, "to": "inbox"])
        let model = model(try flyer(), server, files)
        await model.check()
        XCTAssertTrue(model.ready, "an older server that says nothing of the inbox is asked")
        model.note = "  For Tuesday "
        await model.send()
        let call = try XCTUnwrap(server.calls(to: path).first)
        XCTAssertEqual(call.headers["X-Panel-Token"], "key-1")
        XCTAssertEqual(call.headers["Content-Length"], String(call.raw.count))
        XCTAssertEqual(field("to", in: call.raw), "inbox")
        XCTAssertEqual(field("note", in: call.raw), "For Tuesday")
        XCTAssertNotNil(call.raw.range(of: Data("filename=\"School flyer.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".utf8)))
        XCTAssertNotNil(call.raw.range(of: pdf), "the file itself, untouched")
        XCTAssertEqual(model.said, .sent)
        XCTAssertFalse(model.ready, "once is enough")
        XCTAssertTrue(outbox(server, files).items.isEmpty)
    }

    func testALinkAndWordsGoAsWords() async throws {
        XCTAssertEqual(InboxShare.words(text: "", url: "https://example.com/a"), "https://example.com/a",
                       "a link alone stays alone: the server may keep it as a photo by its link")
        XCTAssertEqual(InboxShare.words(text: " Look ", url: "https://example.com/a"), "Look\n\nhttps://example.com/a")
        XCTAssertEqual(InboxShare.words(text: "See https://example.com/a", url: "https://example.com/a"), "See https://example.com/a")
        let server = PersonalServer(), files = files()
        let model = model(.words("Soccer on Tuesday at 5\nBring water"), server, files)
        await model.send()
        let raw = try XCTUnwrap(server.calls(to: path).first).raw
        XCTAssertNotNil(raw.range(of: Data("name=\"text\"\r\n\r\nSoccer on Tuesday at 5\nBring water\r\n".utf8)))
        XCTAssertNil(raw.range(of: Data("filename".utf8)))
        XCTAssertEqual(model.said, .sent)
    }

    func testWithNoServerItWaitsOnThePhoneAndTheAppSendsItOnce() async throws {
        let server = PersonalServer(), files = files()
        server.deadHosts = ["192.0.2.10"]
        let model = model(try flyer(), server, files)
        await model.check()
        await model.send()
        XCTAssertEqual(model.said, .kept)
        XCTAssertFalse(model.ready)
        let queue = outbox(server, files)
        let item = try XCTUnwrap(queue.items.first)
        XCTAssertEqual(item.label, "School flyer.pdf", "what the app's settings call it")
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(queue.file(of: item))), pdf, "its own copy")
        // The widgets send ticks alone.
        server.deadHosts = []
        let before = server.calls(to: path).count
        _ = await queue.flush(kinds: WidgetQueue.kinds)
        XCTAssertEqual(server.calls(to: path).count, before)
        let report = await queue.flush()
        XCTAssertEqual(report.outcomes[item.id], .sent)
        let call = try XCTUnwrap(server.calls(to: path).last)
        XCTAssertEqual(field("client_id", in: call.raw), item.id)
        XCTAssertNotNil(call.raw.range(of: pdf))
        XCTAssertTrue(queue.items.isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: try XCTUnwrap(queue.file(of: item)).path))
    }

    func testOnlyWhatIsSharedGoesNotWhatElseWaits() async throws {
        let server = PersonalServer(), files = files()
        let queue = outbox(server, files)
        queue.add(Pending(id: "older", kind: "todo", label: "Milk", body: ["kind": "todo"], addedAt: Date()))
        await model(.words("Hello"), server, files).send()
        XCTAssertEqual(queue.items.map(\.id), ["older"])
    }

    func testAGuestWhoseTimeHasEndedIsToldInASentence() async throws {
        let server = PersonalServer(), files = files()
        server.quickAnswer = (200, ["inbox": false])
        let first = model(try flyer(), server, files)
        await first.check()
        XCTAssertEqual(first.phase, .stopped("Your profile can’t send to the household inbox."))
        await first.send()
        XCTAssertTrue(server.calls(to: path).isEmpty)
        // Refused as it was sent: said, and nothing is left behind.
        server.quickAnswer = (200, [:])
        server.shareAnswer = (403, ["detail": "Guest access has ended."])
        let second = model(try flyer(), server, files)
        await second.send()
        XCTAssertEqual(second.said?.words, "Your profile can’t send to the household inbox.")
        XCTAssertTrue(second.ready, "still in front of them")
        XCTAssertTrue(outbox(server, files).items.isEmpty)
        server.shareAnswer = (422, ["detail": "Only a photo or a PDF can go to the household inbox."])
        await second.send()
        XCTAssertEqual(second.said?.words, "Only a photo or a PDF can go to the household inbox.")
    }

    func testTooLargeOrTooLongIsSaidBeforeSending() throws {
        let server = PersonalServer(), files = files()
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        XCTAssertTrue(FileManager.default.createFile(atPath: url.path, contents: nil))
        defer { try? FileManager.default.removeItem(at: url) }
        let handle = try FileHandle(forWritingTo: url)
        try handle.truncate(atOffset: UInt64(InboxShare.maxBytes + 1))
        try handle.close()
        XCTAssertEqual(model(.file(.init(url: url, name: "Big.pdf", mime: "application/pdf")), server, files).phase,
                       .stopped("That file is larger than 25 MB."))
        XCTAssertEqual(model(.words(String(repeating: "a", count: 20_001)), server, files).phase,
                       .stopped("That’s too long to share. Share part of it."))
        XCTAssertEqual(model(.words(String(repeating: "a", count: 20_000)), server, files).phase, .ready)
    }

    func testWhatCannotBeKeptIsSaidAndNothingOlderGivesWay() async throws {
        let server = PersonalServer(), files = files()
        let queue = outbox(server, files)
        for n in 0..<OutboxPolicy.maxItems {
            queue.add(Pending(id: "t\(n)", kind: "todo", label: "", body: [:], addedAt: Date()))
        }
        let model = model(try flyer(), server, files)
        await model.send()
        XCTAssertEqual(model.said, .lost)
        XCTAssertEqual(queue.items.count, OutboxPolicy.maxItems)
        XCTAssertEqual(queue.items.first?.id, "t0")
        // No folder to keep it in.
        let nowhere = InboxShareModel(item: try flyer(), outbox: outbox(server, SharedFiles(directory: nil))) { nil }
        await nowhere.send()
        XCTAssertEqual(nowhere.said, .lost)
    }

    func testAPDFIsToldByItsOwnBytesAndItsNameFitsAForm() throws {
        guard case .file(let real) = try flyer(), case .file(let fake) = try flyer(Data("PK zip".utf8)) else { return XCTFail("no file") }
        XCTAssertTrue(InboxShare.isPDF(real.url))
        XCTAssertFalse(InboxShare.isPDF(fake.url))
        XCTAssertEqual(InboxShare.safeName("a\"b\r\nX-Evil: 1.pdf"), "abX-Evil 1.pdf")
        XCTAssertEqual(InboxShare.safeName("\"\""), "shared")
        XCTAssertEqual(InboxShare.safeName("Élève 2.pdf"), "Élève 2.pdf")
    }

    func testUnpairingLeavesNoCopyBehind() async throws {
        let server = PersonalServer(), files = files()
        server.deadHosts = ["192.0.2.10"]
        await model(try flyer(), server, files).send()
        let queue = outbox(server, files)
        let copy = try XCTUnwrap(queue.items.first.flatMap(queue.file(of:)))
        queue.clear()
        XCTAssertFalse(FileManager.default.fileExists(atPath: copy.path))
    }
}
