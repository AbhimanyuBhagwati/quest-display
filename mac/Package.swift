// swift-tools-version:5.10
import PackageDescription

let package = Package(
    name: "QuestDisplay",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "quest-display", targets: ["QuestDisplay"]),
    ],
    targets: [
        // Objective-C wrapper around CoreGraphics' private virtual-display API.
        .target(name: "VirtualDisplay", path: "Sources/VirtualDisplay"),
        .executableTarget(name: "QuestDisplay", dependencies: ["VirtualDisplay"], path: "Sources/QuestDisplay"),
    ]
)
