import Foundation

/// Prints an event on its own line, above the live status line.
func log(_ text: String) {
    print("\r\u{1B}[2K" + text)
}

/// One stream's one-second counters.
final class StreamStats {
    let label: String

    private let lock = NSLock()
    private var framesSent = 0
    private var bytesSent = 0
    private var framesDropped = 0
    private var macUs: [UInt64] = []
    private var totalUs: [UInt64] = []
    private var questUs: [UInt64] = []

    init(label: String) {
        self.label = label
    }

    func frameSent(bytes: Int) { lock.withLock { framesSent += 1; bytesSent += bytes } }
    func frameDropped() { lock.withLock { framesDropped += 1 } }

    /// Time from the frame being on the Mac's screen to its encoded bytes being ready.
    func encoded(macUs value: UInt64) { lock.withLock { macUs.append(value) } }

    func acknowledged(totalUs total: UInt64, questUs quest: UInt64) {
        lock.withLock {
            totalUs.append(total)
            questUs.append(quest)
        }
    }

    struct Snapshot {
        var sent: Int
        var bytes: Int
        var dropped: Int
        var mac: [UInt64]
        var total: [UInt64]
        var quest: [UInt64]
    }

    func takeSnapshot() -> Snapshot {
        lock.withLock {
            let snapshot = Snapshot(
                sent: framesSent, bytes: bytesSent, dropped: framesDropped,
                mac: macUs, total: totalUs, quest: questUs)
            framesSent = 0
            bytesSent = 0
            framesDropped = 0
            macUs.removeAll(keepingCapacity: true)
            totalUs.removeAll(keepingCapacity: true)
            questUs.removeAll(keepingCapacity: true)
            return snapshot
        }
    }
}

/// The live status line, covering every open stream:
///
///     60 fps · 12.4 Mbps · latency 17.1 ms (p95 19.8) = Mac 11.2 + USB 1.9 + Quest 4.0
///     Main display 60 fps 17 ms │ Desktop 2 idle │ Desktop 3 24 fps 18 ms
final class StatusBoard {
    static let shared = StatusBoard()

    private let lock = NSLock()
    private var streams: [StreamStats] = []
    private var timer: DispatchSourceTimer?

    func add(_ stats: StreamStats) { lock.withLock { streams.append(stats) } }
    func remove(_ stats: StreamStats) { lock.withLock { streams.removeAll { $0 === stats } } }

    func start() {
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "stats"))
        timer.schedule(deadline: .now() + .seconds(1), repeating: .seconds(1))
        timer.setEventHandler { [weak self] in self?.printLine() }
        timer.resume()
        self.timer = timer
    }

    private func printLine() {
        let streams = lock.withLock { self.streams }
        let line: String
        if streams.isEmpty {
            line = "Waiting for the Quest — open Quest Display in the headset and pick a display or add a desktop…"
        } else if streams.count == 1 {
            line = detailed(streams[0].takeSnapshot())
        } else {
            line = streams.map { compact($0.label, $0.takeSnapshot()) }.joined(separator: " │ ")
        }
        print("\r\u{1B}[2K" + line, terminator: "")
    }

    private func detailed(_ s: StreamStats.Snapshot) -> String {
        guard s.sent > 0 else { return "Connected · idle (nothing changed, nothing sent)" }
        var line = String(format: "%3d fps · %5.1f Mbps", s.sent, Double(s.bytes) * 8 / 1_000_000)
        if !s.total.isEmpty {
            let totalMs = average(s.total)
            let macMs = average(s.mac)
            let questMs = average(s.quest)
            line += String(
                format: " · latency %.1f ms (p95 %.1f) = Mac %.1f + USB %.1f + Quest %.1f",
                totalMs, percentile(s.total, 0.95), macMs, Swift.max(totalMs - macMs - questMs, 0), questMs)
        }
        if s.dropped > 0 { line += " · skipped \(s.dropped)" }
        return line
    }

    private func compact(_ label: String, _ s: StreamStats.Snapshot) -> String {
        let name = label.count > 18 ? String(label.prefix(17)) + "…" : label
        guard s.sent > 0 else { return "\(name) idle" }
        var part = "\(name) \(s.sent) fps"
        if !s.total.isEmpty { part += String(format: " %.0f ms", average(s.total)) }
        return part
    }

    private func average(_ values: [UInt64]) -> Double {
        values.isEmpty ? 0 : Double(values.reduce(0, +)) / Double(values.count) / 1000
    }

    private func percentile(_ values: [UInt64], _ p: Double) -> Double {
        let sorted = values.sorted()
        return Double(sorted[min(Int(Double(sorted.count) * p), sorted.count - 1)]) / 1000
    }
}
