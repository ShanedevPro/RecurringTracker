import Foundation

@MainActor
final class TrackerStore: ObservableObject {
    @Published var section: TrackerSection = .items
    @Published var events: [TrackerEvent] = []
    @Published var history: [HistoryEntry] = []
    @Published var syncItems: [String: CalendarSyncState] = [:]
    @Published var defaults: ItemDefaults?

    @Published var selectedItemID: String?
    @Published var selectedTrashID: String?
    @Published var selectedHistoryID: HistoryEntry.ID?
    @Published var detailMode: DetailMode = .empty
    @Published var draft: ItemDraft?
    @Published var pasteImportText = ""
    @Published var isImportExpanded = false
    @Published var statusMessage = "Ready."
    @Published var itemSearch = ""
    @Published var dueScope = "all"
    @Published var statusFilter = "all"

    private let cli = TrackerCLI()

    var activeItems: [TrackerEvent] {
        events.filter { !$0.isDeleted }.sorted { lhs, rhs in
            if lhs.nextDueDate != rhs.nextDueDate { return lhs.nextDueDate < rhs.nextDueDate }
            return lhs.title.localizedCaseInsensitiveCompare(rhs.title) == .orderedAscending
        }
    }

    var filteredActiveItems: [TrackerEvent] {
        activeItems.filter { event in
            let matchesSearch: Bool
            let query = itemSearch.trimmingCharacters(in: .whitespacesAndNewlines)
            if query.isEmpty {
                matchesSearch = true
            } else {
                matchesSearch =
                    event.title.localizedCaseInsensitiveContains(query) ||
                    event.category.localizedCaseInsensitiveContains(query) ||
                    event.notes.localizedCaseInsensitiveContains(query)
            }

            let matchesDueScope: Bool
            switch dueScope {
            case "today":
                matchesDueScope = event.status == "in_progress" && event.dueInDays <= 0
            case "7d":
                matchesDueScope = event.status == "in_progress" && event.dueInDays <= 7
            case "30d":
                matchesDueScope = event.status == "in_progress" && event.dueInDays <= 30
            default:
                matchesDueScope = true
            }

            let matchesStatus: Bool
            switch statusFilter {
            case "completed_round":
                matchesStatus = event.isCompletedRound
            case "paused":
                matchesStatus = event.isPaused
            case "in_progress":
                matchesStatus = !event.isDeleted && !event.isPaused && !event.isCompletedRound
            default:
                matchesStatus = true
            }

            return matchesSearch && matchesDueScope && matchesStatus
        }
    }

    var inProgressItems: [TrackerEvent] {
        activeItems.filter { $0.status == "in_progress" && !$0.isCompletedRound }
    }

    var dueTodayCount: Int {
        inProgressItems.filter { $0.dueInDays <= 0 }.count
    }

    var due7DaysCount: Int {
        inProgressItems.filter { $0.dueInDays <= 7 }.count
    }

    var completedRoundCount: Int {
        activeItems.filter(\.isCompletedRound).count
    }

    var pausedCount: Int {
        activeItems.filter(\.isPaused).count
    }

    var hasActiveItemFilters: Bool {
        !itemSearch.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || dueScope != "all" || statusFilter != "all"
    }

    var trashItems: [TrackerEvent] {
        events.filter(\.isDeleted).sorted { lhs, rhs in
            if lhs.nextDueDate != rhs.nextDueDate { return lhs.nextDueDate < rhs.nextDueDate }
            return lhs.title.localizedCaseInsensitiveCompare(rhs.title) == .orderedAscending
        }
    }

    var selectedItem: TrackerEvent? {
        guard let selectedItemID else { return nil }
        return events.first(where: { $0.id == selectedItemID })
    }

    var selectedTrashItem: TrackerEvent? {
        guard let selectedTrashID else { return nil }
        return events.first(where: { $0.id == selectedTrashID })
    }

    var selectedHistoryEntry: HistoryEntry? {
        guard let selectedHistoryID else { return nil }
        return history.first(where: { $0.id == selectedHistoryID })
    }

    func reload(selectItem itemID: String? = nil, selectTrash trashID: String? = nil) {
        do {
            let snapshot = try cli.exportState()
            events = snapshot.events
            history = snapshot.history.sorted { $0.ts > $1.ts }
            syncItems = snapshot.sync
            defaults = snapshot.defaults

            let activeIDs = Set(activeItems.map(\.id))
            let trashIDs = Set(trashItems.map(\.id))
            if let itemID, activeIDs.contains(itemID) {
                selectedItemID = itemID
            } else if let current = selectedItemID, activeIDs.contains(current) {
                selectedItemID = current
            } else {
                selectedItemID = nil
            }
            if let trashID, trashIDs.contains(trashID) {
                selectedTrashID = trashID
            } else if let current = selectedTrashID, trashIDs.contains(current) {
                selectedTrashID = current
            } else {
                selectedTrashID = nil
            }
            if let selectedHistoryID, !history.contains(where: { $0.id == selectedHistoryID }) {
                self.selectedHistoryID = nil
            }

            switch section {
            case .items:
                if detailMode == .create || detailMode == .edit {
                    break
                }
                detailMode = selectedItemID == nil ? .empty : .view
                if let selectedItem {
                    draft = ItemDraft(event: selectedItem)
                } else {
                    draft = defaults.map(ItemDraft.init)
                }
            case .trash:
                detailMode = .view
            case .history:
                detailMode = .view
            }
        } catch {
            statusMessage = "Reload failed: \(error.localizedDescription)"
        }
    }

    func setSection(_ newSection: TrackerSection) {
        section = newSection
        switch newSection {
        case .items:
            detailMode = selectedItemID == nil ? .empty : .view
            if let selectedItem {
                draft = ItemDraft(event: selectedItem)
            }
        case .history:
            detailMode = .view
        case .trash:
            detailMode = .view
        }
    }

    func selectItem(id: String?) {
        selectedItemID = id
        guard let id, let event = events.first(where: { $0.id == id && !$0.isDeleted }) else {
            detailMode = .empty
            draft = defaults.map(ItemDraft.init)
            return
        }
        draft = ItemDraft(event: event)
        detailMode = .view
    }

    func selectTrash(id: String?) {
        selectedTrashID = id
    }

    func selectHistory(id: HistoryEntry.ID?) {
        selectedHistoryID = id
    }

    func startCreate() {
        if let defaults {
            draft = ItemDraft(defaults: defaults)
        }
        selectedItemID = nil
        detailMode = .create
        section = .items
        statusMessage = "Creating a new item."
    }

    func resetItemFilters() {
        itemSearch = ""
        dueScope = "all"
        statusFilter = "all"
    }

    func startEdit() {
        guard let selectedItem else { return }
        draft = ItemDraft(event: selectedItem)
        detailMode = .edit
        statusMessage = "Editing \(selectedItem.title)."
    }

    func cancelEditing() {
        if let selectedItem {
            draft = ItemDraft(event: selectedItem)
            detailMode = .view
        } else {
            draft = defaults.map(ItemDraft.init)
            detailMode = .empty
        }
        isImportExpanded = false
        pasteImportText = ""
        statusMessage = "Canceled."
    }

    func parseImport() {
        guard !pasteImportText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            statusMessage = "Paste content first."
            return
        }
        do {
            draft = try cli.parseImport(pasteImportText)
            if detailMode == .empty {
                detailMode = .create
            }
            statusMessage = "Imported fields into the form."
        } catch {
            statusMessage = "Parse failed: \(error.localizedDescription)"
        }
    }

    func saveDraft() {
        guard let draft else { return }
        do {
            if detailMode == .create {
                let result = try cli.create(payload: draft)
                reload(selectItem: result.eventID)
                detailMode = .view
                statusMessage = result.message
            } else if let selectedItemID {
                let result = try cli.update(eventID: selectedItemID, payload: draft)
                reload(selectItem: result.eventID)
                detailMode = .view
                statusMessage = result.message
            }
            isImportExpanded = false
            pasteImportText = ""
        } catch {
            statusMessage = "Save failed: \(error.localizedDescription)"
        }
    }

    func availableActions(for event: TrackerEvent) -> [ItemAction] {
        var actions: [ItemAction] = [.edit]
        if event.isCompletedRound {
            actions.append(.startNextRound)
        } else if !event.isDeleted {
            actions.append(.complete)
        }
        actions.append(contentsOf: [.delete, .sync, .clearCalendar])
        return actions
    }

    func performItemAction(_ action: ItemAction) {
        guard let selectedItem else { return }
        do {
            let result: CLIActionResult
            switch action {
            case .edit:
                startEdit()
                return
            case .complete:
                result = try cli.complete(eventID: selectedItem.id)
                reload(selectItem: result.eventID)
            case .startNextRound:
                result = try cli.startNextRound(eventID: selectedItem.id)
                reload(selectItem: result.eventID)
            case .delete:
                result = try cli.delete(eventID: selectedItem.id)
                section = .trash
                reload(selectTrash: result.eventID)
            case .sync:
                result = try cli.sync(eventID: selectedItem.id)
                reload(selectItem: result.eventID)
            case .clearCalendar:
                result = try cli.clearCalendar(eventID: selectedItem.id)
                reload(selectItem: result.eventID)
            }
            statusMessage = result.message
        } catch {
            statusMessage = "Action failed: \(error.localizedDescription)"
        }
    }

    func restoreTrashItem() {
        guard let selectedTrashItem else { return }
        do {
            let result = try cli.restoreTrash(eventID: selectedTrashItem.id)
            section = .items
            reload(selectItem: result.eventID)
            statusMessage = result.message
        } catch {
            statusMessage = "Restore failed: \(error.localizedDescription)"
        }
    }

    func permanentlyDeleteTrashItem() {
        guard let selectedTrashItem else { return }
        do {
            let result = try cli.purge(eventID: selectedTrashItem.id)
            reload()
            statusMessage = result.message
        } catch {
            statusMessage = "Delete failed: \(error.localizedDescription)"
        }
    }

    func emptyTrash() {
        do {
            let result = try cli.emptyTrash()
            reload()
            statusMessage = result.message
        } catch {
            statusMessage = "Empty trash failed: \(error.localizedDescription)"
        }
    }
}

struct CLIActionResult: Decodable {
    let message: String
    let eventID: String?

    enum CodingKeys: String, CodingKey {
        case message
        case eventID = "event_id"
    }
}

enum CLIError: LocalizedError {
    case invalidOutput
    case toolError(String)
    case processFailure(String)

    var errorDescription: String? {
        switch self {
        case .invalidOutput:
            return "Tracker CLI returned invalid JSON."
        case .toolError(let message):
            return message
        case .processFailure(let message):
            return message
        }
    }
}

struct TrackerCLI {
    private let decoder = JSONDecoder()
    private let encoder = JSONEncoder()

    private var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
    }

    private var cliURL: URL {
        repoRoot.appendingPathComponent("tools/recurring_tracker/tracker_cli.py")
    }

    func exportState() throws -> TrackerSnapshot {
        try runJSON(["export-state"], stdin: nil, as: TrackerSnapshot.self)
    }

    func parseImport(_ raw: String) throws -> ItemDraft {
        try runJSON(["parse-import"], stdin: Data(raw.utf8), as: ItemDraft.self)
    }

    func create(payload: ItemDraft) throws -> CLIActionResult {
        try runJSON(["create"], stdin: try encoder.encode(payload), as: CLIActionResult.self)
    }

    func update(eventID: String, payload: ItemDraft) throws -> CLIActionResult {
        try runJSON(["update", "--event-id", eventID], stdin: try encoder.encode(payload), as: CLIActionResult.self)
    }

    func complete(eventID: String) throws -> CLIActionResult {
        try runJSON(["complete", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func startNextRound(eventID: String) throws -> CLIActionResult {
        try runJSON(["start-next-round", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func delete(eventID: String) throws -> CLIActionResult {
        try runJSON(["delete", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func sync(eventID: String) throws -> CLIActionResult {
        try runJSON(["sync", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func clearCalendar(eventID: String) throws -> CLIActionResult {
        try runJSON(["clear-calendar", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func restoreTrash(eventID: String) throws -> CLIActionResult {
        try runJSON(["restore-trash", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func purge(eventID: String) throws -> CLIActionResult {
        try runJSON(["purge", "--event-id", eventID], stdin: nil, as: CLIActionResult.self)
    }

    func emptyTrash() throws -> CLIActionResult {
        try runJSON(["empty-trash"], stdin: nil, as: CLIActionResult.self)
    }

    private func runJSON<T: Decodable>(_ args: [String], stdin: Data?, as type: T.Type) throws -> T {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3", cliURL.path] + args
        process.currentDirectoryURL = repoRoot

        let output = Pipe()
        let error = Pipe()
        process.standardOutput = output
        process.standardError = error

        if let stdin {
            let input = Pipe()
            process.standardInput = input
            try process.run()
            input.fileHandleForWriting.write(stdin)
            input.fileHandleForWriting.closeFile()
        } else {
            try process.run()
        }

        process.waitUntilExit()

        let stdout = output.fileHandleForReading.readDataToEndOfFile()
        let stderr = error.fileHandleForReading.readDataToEndOfFile()
        if process.terminationStatus != 0 {
            let message = String(data: stderr, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
            throw CLIError.processFailure(message?.isEmpty == false ? message! : "Tracker CLI failed.")
        }

        guard !stdout.isEmpty else {
            throw CLIError.invalidOutput
        }

        if let envelope = try? decoder.decode(ErrorEnvelope.self, from: stdout), let message = envelope.error {
            throw CLIError.toolError(message)
        }

        return try decoder.decode(T.self, from: stdout)
    }
}

private struct ErrorEnvelope: Decodable {
    let error: String?
}
