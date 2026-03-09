import SwiftUI

@main
struct RecurringTrackerMacApp: App {
    @StateObject private var store = TrackerStore()

    var body: some Scene {
        WindowGroup("Recurring Tracker") {
            RootView()
                .environmentObject(store)
                .frame(minWidth: 980, minHeight: 720)
                .task {
                    store.reload()
                }
        }
        .defaultSize(width: 1400, height: 900)
    }
}
