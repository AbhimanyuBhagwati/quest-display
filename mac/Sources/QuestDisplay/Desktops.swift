import CoreGraphics
import Foundation
import ScreenCaptureKit
import VirtualDisplay

/// A display the Quest can show: the Mac's own screens, plus the virtual desktops we create.
struct DisplayInfo {
    let id: CGDirectDisplayID
    let name: String
    let pointWidth: Int
    let pointHeight: Int
    let pixelWidth: Int
    let pixelHeight: Int
    let isMain: Bool
    /// One of our virtual desktops (can be removed from the headset).
    let isDesktop: Bool
}

/// Creates and removes virtual desktops: extra monitors that exist only in the headset. macOS treats them like
/// plugged-in displays, so windows can be dragged onto them and the cursor moves across to them. They last
/// until removed or until quest-display quits; their windows then move back to the Mac's own screens.
final class Desktops {
    static let shared = Desktops()

    /// Size in points; with hiDPI, rendered at twice that in pixels for crisper text.
    var width = 1600
    var height = 1000
    var hiDPI = true

    private let lock = NSLock()
    private var created: [(number: Int, display: QDVirtualDisplay)] = []
    /// Removed desktops linger for a moment while macOS tears them down; don't list them meanwhile.
    private var removedIDs: Set<CGDirectDisplayID> = []

    var isSupported: Bool { QDVirtualDisplay.isSupported() }

    /// Creates a desktop and returns its display ID, or nil if macOS won't create one. It comes online a moment
    /// later; `activate` waits for that and moves it into place.
    func add() -> CGDirectDisplayID? {
        onMain {
            let taken = Set(lock.withLock { created.map(\.number) })
            let number = (2...).first { !taken.contains($0) }!  // the Mac's own screen counts as desktop 1
            guard let display = QDVirtualDisplay(
                name: "Quest Desktop \(number)", width: UInt32(width), height: UInt32(height),
                hiDPI: hiDPI, serial: UInt32(number))
            else { return nil }
            lock.withLock {
                created.append((number, display))
                created.sort { $0.number < $1.number }
            }
            return display.displayID
        }
    }

    /// Waits (up to `timeout`) for a new desktop to come online, then lines the desktops up to the right of the
    /// main display. Returns false if it never showed up.
    @discardableResult
    func activate(_ id: CGDirectDisplayID, timeout: TimeInterval = 3) async -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if displays().contains(where: { $0.id == id }) {
                onMain { arrangeDesktops() }
                return true
            }
            try? await Task.sleep(for: .milliseconds(50))
        }
        return false
    }

    /// Removes a desktop; macOS moves its windows back to the remaining displays.
    @discardableResult
    func remove(_ id: CGDirectDisplayID) -> Bool {
        onMain {
            let removed = lock.withLock {
                let before = created.count
                created.removeAll { $0.display.displayID == id }  // releasing it destroys the display
                if created.count < before { removedIDs.insert(id) }
                return created.count < before
            }
            if removed { arrangeDesktops() }
            return removed
        }
    }

    /// Removes every desktop, e.g. on quit. macOS would also do it when the process ends, but not promptly while
    /// the Mac's screens are asleep.
    func removeAll() {
        onMain { lock.withLock { created.removeAll() } }
    }

    func number(of id: CGDirectDisplayID) -> Int? {
        lock.withLock { created.first { $0.display.displayID == id }?.number }
    }

    var desktopIDs: [CGDirectDisplayID] {
        lock.withLock { created.map(\.display.displayID) }
    }

    /// Every active display: main first, then the Mac's other screens, then our desktops in order.
    func displays() -> [DisplayInfo] {
        // Once a process has looked at the displays, CoreGraphics' cached active list and display modes in that
        // process never pick up displays created later (other processes see them fine). The online list and
        // the per-display active flag stay current, so build the list from those.
        var count: UInt32 = 0
        CGGetOnlineDisplayList(0, nil, &count)
        var ids = [CGDirectDisplayID](repeating: 0, count: Int(count))
        CGGetOnlineDisplayList(count, &ids, &count)

        let main = CGMainDisplayID()
        let removed = lock.withLock { removedIDs }
        var physicalNumber = 1
        let infos = ids.prefix(Int(count)).compactMap { id -> DisplayInfo? in
            guard !removed.contains(id), CGDisplayIsActive(id) != 0, CGDisplayMirrorsDisplay(id) == kCGNullDirectDisplay
            else { return nil }
            let desktopNumber = number(of: id)
            // A desktop created after that first look has no mode here; we know its size anyway.
            let mode = CGDisplayCopyDisplayMode(id)
            guard mode != nil || desktopNumber != nil else { return nil }
            let scale = hiDPI ? 2 : 1
            let name: String
            if id == main {
                name = "Main display"
            } else if let desktopNumber {
                name = "Desktop \(desktopNumber)"
            } else {
                physicalNumber += 1
                name = "Display \(physicalNumber)"
            }
            return DisplayInfo(
                id: id, name: name,
                pointWidth: mode?.width ?? width, pointHeight: mode?.height ?? height,
                pixelWidth: mode?.pixelWidth ?? width * scale, pixelHeight: mode?.pixelHeight ?? height * scale,
                isMain: id == main, isDesktop: desktopNumber != nil)
        }
        return infos.sorted { lhs, rhs in
            if lhs.isMain != rhs.isMain { return lhs.isMain }
            if lhs.isDesktop != rhs.isDesktop { return !lhs.isDesktop }
            return (number(of: lhs.id) ?? 0) < (number(of: rhs.id) ?? 0)
        }
    }

    /// Lines the desktops up to the right of the main display, in number order, so moving the cursor off the
    /// main display's right edge reaches Desktop 2, then Desktop 3, and so on. (macOS would otherwise put
    /// them to the left, newest first.) They can still be rearranged in System Settings → Displays.
    private func arrangeDesktops() {
        let ids = desktopIDs
        guard !ids.isEmpty else { return }
        let main = CGDisplayBounds(CGMainDisplayID())
        var config: CGDisplayConfigRef?
        guard CGBeginDisplayConfiguration(&config) == .success else { return }
        var x = main.maxX
        for id in ids {
            CGConfigureDisplayOrigin(config, id, Int32(x), Int32(main.minY))
            x += CGFloat(width)
        }
        CGCompleteDisplayConfiguration(config, .forSession)
    }

    /// Runs `work` on the main queue. Checks the queue, not the thread: after `dispatchMain()` the main queue
    /// runs on a worker thread, so `isMainThread` is false inside main-queue work (e.g. the Ctrl-C handler) and
    /// `main.sync` from there would deadlock (libdispatch traps).
    private func onMain<T>(_ work: () -> T) -> T {
        Thread.isMainThread || DispatchQueue.getSpecific(key: Self.mainQueueKey) == true
            ? work() : DispatchQueue.main.sync(execute: work)
    }

    private static let mainQueueKey: DispatchSpecificKey<Bool> = {
        let key = DispatchSpecificKey<Bool>()
        DispatchQueue.main.setSpecific(key: key, value: true)
        return key
    }()
}

/// The ScreenCaptureKit handle for a display, waiting a moment for newly created desktops to show up.
func shareableDisplay(_ id: CGDirectDisplayID, timeout: TimeInterval = 3) async throws -> SCDisplay? {
    let deadline = Date().addingTimeInterval(timeout)
    repeat {
        let displays = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true).displays
        if let display = displays.first(where: { $0.displayID == id }) { return display }
        try await Task.sleep(for: .milliseconds(150))
    } while Date() < deadline
    return nil
}

/// The largest size that fits in `maxWidth`×`maxHeight` without upscaling, keeping the aspect ratio.
/// Even dimensions, because 4:2:0 video needs them.
func fitSize(width: Int, height: Int, maxWidth: Int, maxHeight: Int) -> (width: Int, height: Int) {
    let scale = min(1, Double(maxWidth) / Double(max(width, 1)), Double(maxHeight) / Double(max(height, 1)))
    return (max(Int(Double(width) * scale), 64) & ~1, max(Int(Double(height) * scale), 64) & ~1)
}
