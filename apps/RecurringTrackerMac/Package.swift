// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "RecurringTrackerMac",
    platforms: [
        .macOS(.v14),
    ],
    products: [
        .executable(name: "RecurringTrackerMac", targets: ["RecurringTrackerMac"]),
    ],
    targets: [
        .executableTarget(
            name: "RecurringTrackerMac",
            path: "Sources/RecurringTrackerMac"
        ),
    ]
)
