import SwiftUI

struct RootView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        NavigationSplitView {
            List(TrackerSection.allCases, selection: $store.section) { section in
                Label(section.rawValue, systemImage: icon(for: section))
                    .tag(section)
            }
            .navigationTitle("Recurring Tracker")
            .listStyle(.sidebar)
            .onChange(of: store.section) { _, newValue in
                store.setSection(newValue)
            }
            .navigationSplitViewColumnWidth(min: 150, ideal: 180, max: 220)
        } detail: {
            Group {
                switch store.section {
                case .items:
                    itemsWorkspace
                case .history:
                    historyWorkspace
                case .trash:
                    trashWorkspace
                }
            }
        }
        .navigationSplitViewStyle(.balanced)
        .safeAreaInset(edge: .bottom) {
            HStack {
                Text(store.statusMessage)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                Spacer()
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(.bar)
        }
    }

    private func icon(for section: TrackerSection) -> String {
        switch section {
        case .items:
            return "list.bullet.rectangle"
        case .history:
            return "clock.arrow.circlepath"
        case .trash:
            return "trash"
        }
    }

    @ViewBuilder
    private var itemsWorkspace: some View {
        if store.detailMode == .empty {
            ItemsTableView()
        } else {
            HSplitView {
                ItemsTableView()
                    .frame(minWidth: 420, idealWidth: 760, maxWidth: .infinity, maxHeight: .infinity)
                ItemDetailView()
                    .frame(minWidth: 320, idealWidth: 560, maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }

    private var historyWorkspace: some View {
        HSplitView {
            HistoryTableView()
                .frame(minWidth: 420, idealWidth: 760, maxWidth: .infinity, maxHeight: .infinity)
            HistoryDetailView()
                .frame(minWidth: 320, idealWidth: 520, maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private var trashWorkspace: some View {
        HSplitView {
            TrashTableView()
                .frame(minWidth: 420, idealWidth: 760, maxWidth: .infinity, maxHeight: .infinity)
            TrashDetailView()
                .frame(minWidth: 320, idealWidth: 520, maxWidth: .infinity, maxHeight: .infinity)
        }
    }

}

struct ItemsTableView: View {
    @EnvironmentObject private var store: TrackerStore
    @State private var sortOrder = [KeyPathComparator(\TrackerEvent.nextDueDate), KeyPathComparator(\TrackerEvent.title)]
    @State private var searchText = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            toolbar
            statsStrip

            ZStack {
                Table(of: TrackerEvent.self, selection: $store.selectedItemID, sortOrder: $sortOrder) {
                    TableColumn("Title") { item in
                        Text(item.title)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    TableColumn("Category") { item in
                        Text(item.category)
                            .lineLimit(1)
                    }
                    TableColumn("State") { item in
                        StateBadge(event: item)
                    }
                    TableColumn("Mode") { item in
                        Text(item.mode)
                            .lineLimit(1)
                    }
                    TableColumn("Schedule") { item in
                        Text(item.scheduleLabel)
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                    TableColumn("Next Due") { item in
                        Text(item.nextDueDate)
                            .monospacedDigit()
                    }
                    TableColumn("Due In Days") { item in
                        DuePill(days: item.dueInDays)
                    }
                    TableColumn("Calendar") { item in
                        Text(item.calendarLabel)
                    }
                    TableColumn("Last Completed") { item in
                        Text(item.lastCompletedAt.isEmpty ? "—" : item.lastCompletedAt)
                    }
                } rows: {
                    ForEach(store.filteredActiveItems) { item in
                        TableRow(item)
                    }
                }
                if store.filteredActiveItems.isEmpty {
                    ContentUnavailableView(
                        store.hasActiveItemFilters ? "No Matching Items" : "No Items",
                        systemImage: "tray",
                        description: Text(store.hasActiveItemFilters ? "Adjust the search or filters to see items." : "Create your first recurring item.")
                    )
                }
            }
            .onChange(of: store.selectedItemID) { _, newValue in
                store.selectItem(id: newValue)
            }
            .onChange(of: sortOrder) { _, newOrder in
                store.events.sort(using: newOrder)
            }
        }
        .padding(18)
    }

    private var toolbar: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("事项")
                    .font(.title2.weight(.semibold))
                Spacer()
                if store.hasActiveItemFilters {
                    Button("Reset Filters") {
                        store.resetItemFilters()
                        searchText = ""
                    }
                    .buttonStyle(.bordered)
                }
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 10) {
                    statusMenu
                    dueScopeMenu
                    Spacer(minLength: 0)
                    newItemButton
                }
                VStack(alignment: .leading, spacing: 10) {
                    HStack(spacing: 10) {
                        statusMenu
                        dueScopeMenu
                    }
                    HStack {
                        Spacer()
                        newItemButton
                    }
                }
            }
            searchField
        }
        .onAppear {
            searchText = store.itemSearch
        }
    }

    private var statsStrip: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                StatTile(title: "Active", value: "\(store.inProgressItems.count)", tint: .blue)
                StatTile(title: "Due Today", value: "\(store.dueTodayCount)", tint: store.dueTodayCount > 0 ? .red : .secondary)
                StatTile(title: "Due 7d", value: "\(store.due7DaysCount)", tint: store.due7DaysCount > 0 ? .orange : .secondary)
                StatTile(title: "Completed", value: "\(store.completedRoundCount)", tint: .green)
                StatTile(title: "Paused", value: "\(store.pausedCount)", tint: .gray)
            }
            .padding(.vertical, 2)
        }
    }

    private var searchField: some View {
        HStack(spacing: 10) {
            TextField("Search title, category, notes", text: $searchText)
                .textFieldStyle(.roundedBorder)
                .onSubmit {
                    applySearch()
                }
            Button("Search") {
                applySearch()
            }
            .buttonStyle(.borderedProminent)
            Button("Clear") {
                searchText = ""
                applySearch()
            }
            .buttonStyle(.bordered)
            .disabled(searchText.isEmpty && store.itemSearch.isEmpty)
        }
        .frame(maxWidth: .infinity)
    }

    private var newItemButton: some View {
        Button("New Item") {
            store.startCreate()
        }
    }

    private var statusMenu: some View {
        Menu {
            Button("All") { store.statusFilter = "all" }
            Button("In Progress") { store.statusFilter = "in_progress" }
            Button("Completed") { store.statusFilter = "completed_round" }
            Button("Paused") { store.statusFilter = "paused" }
        } label: {
            Label(statusMenuTitle, systemImage: "line.3.horizontal.decrease.circle")
                .frame(minWidth: 170, alignment: .leading)
        }
        .menuStyle(.borderlessButton)
        .buttonStyle(.bordered)
    }

    private var dueScopeMenu: some View {
        Menu {
            Button("Today") { store.dueScope = "today" }
            Button("7d") { store.dueScope = "7d" }
            Button("30d") { store.dueScope = "30d" }
            Button("All") { store.dueScope = "all" }
        } label: {
            Label(dueScopeMenuTitle, systemImage: "calendar")
                .frame(minWidth: 170, alignment: .leading)
        }
        .menuStyle(.borderlessButton)
        .buttonStyle(.bordered)
    }

    private var statusMenuTitle: String {
        switch store.statusFilter {
        case "in_progress":
            return "Status: In Progress"
        case "completed_round":
            return "Status: Completed"
        case "paused":
            return "Status: Paused"
        default:
            return "Status: All"
        }
    }

    private var dueScopeMenuTitle: String {
        switch store.dueScope {
        case "today":
            return "Due Dates: Today"
        case "7d":
            return "Due Dates: 7d"
        case "30d":
            return "Due Dates: 30d"
        default:
            return "Due Dates: All"
        }
    }

    private func applySearch() {
        store.itemSearch = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

struct HistoryTableView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("历史")
                    .font(.title2.weight(.semibold))
                Spacer()
                Text("\(store.history.count) entries")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            ZStack {
                Table(store.history, selection: $store.selectedHistoryID) {
                    TableColumn("Timestamp", value: \.ts)
                    TableColumn("Action", value: \.action)
                    TableColumn("Title") { entry in
                        Text(store.events.first(where: { $0.id == entry.eventId })?.title ?? "—")
                    }
                    TableColumn("Event ID") { entry in
                        Text(entry.eventId ?? "—")
                    }
                    TableColumn("Next Due") { entry in
                        Text(entry.nextDueDate ?? "—")
                    }
                }
                if store.history.isEmpty {
                    ContentUnavailableView("No History Yet", systemImage: "clock.arrow.circlepath", description: Text("Tracker actions will appear here."))
                }
            }
            .onChange(of: store.selectedHistoryID) { _, newValue in
                store.selectHistory(id: newValue)
            }
        }
        .padding(18)
    }
}

struct TrashTableView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("垃圾箱")
                    .font(.title2.weight(.semibold))
                Spacer()
                Text("\(store.trashItems.count) items")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                Button("Empty Trash", role: .destructive) {
                    store.emptyTrash()
                }
                .disabled(store.trashItems.isEmpty)
            }
            ZStack {
                Table(store.trashItems, selection: $store.selectedTrashID) {
                    TableColumn("Title", value: \.title)
                    TableColumn("Category", value: \.category)
                    TableColumn("State") { item in
                        StateBadge(event: item)
                    }
                    TableColumn("Mode", value: \.mode)
                    TableColumn("Schedule") { item in
                        Text(item.scheduleLabel)
                    }
                    TableColumn("Next Due", value: \.nextDueDate)
                    TableColumn("Due In Days") { item in
                        DuePill(days: item.dueInDays)
                    }
                    TableColumn("Calendar") { item in
                        Text(item.calendarLabel)
                    }
                    TableColumn("Last Completed") { item in
                        Text(item.lastCompletedAt.isEmpty ? "—" : item.lastCompletedAt)
                    }
                }
                if store.trashItems.isEmpty {
                    ContentUnavailableView("Trash is Empty", systemImage: "trash", description: Text("Deleted items will appear here."))
                }
            }
            .onChange(of: store.selectedTrashID) { _, newValue in
                store.selectTrash(id: newValue)
            }
        }
        .padding(18)
    }
}

struct ItemDetailView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                if store.detailMode == .edit || store.detailMode == .create {
                    editForm
                } else {
                    readOnlyCard
                }
            }
            .padding(20)
        }
    }

    @ViewBuilder
    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(titleText)
                        .font(.title2.weight(.semibold))
                    Text(subtitleText)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                headerActions
            }
            Divider()
        }
    }

    @ViewBuilder
    private var headerActions: some View {
        if let event = store.selectedItem, store.detailMode == .view {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 10) {
                    primaryActionButton(for: event)
                    editButton
                    overflowMenu(for: event)
                }
                VStack(alignment: .trailing, spacing: 8) {
                    HStack(spacing: 10) {
                        primaryActionButton(for: event)
                        editButton
                    }
                    overflowMenu(for: event)
                }
            }
        }
    }

    @ViewBuilder
    private func primaryActionButton(for event: TrackerEvent) -> some View {
        if event.isCompletedRound {
            Button("Start Next Round") {
                store.performItemAction(.startNextRound)
            }
            .buttonStyle(.borderedProminent)
        } else {
            Button("Complete") {
                store.performItemAction(.complete)
            }
            .buttonStyle(.borderedProminent)
        }
    }

    private var editButton: some View {
        Button("Edit") {
            store.performItemAction(.edit)
        }
        .buttonStyle(.bordered)
    }

    private func overflowMenu(for event: TrackerEvent) -> some View {
        Menu {
            ForEach(store.availableActions(for: event).filter { $0 != .edit && $0 != .complete && $0 != .startNextRound }) { action in
                Button(action.rawValue) {
                    store.performItemAction(action)
                }
            }
        } label: {
            Label("More", systemImage: "ellipsis.circle")
        }
    }

    @ViewBuilder
    private var readOnlyCard: some View {
        if let event = store.selectedItem {
            summaryCard(event: event)
            GroupBox("Overview") {
                VStack(spacing: 12) {
                    DetailField(label: "ID", value: event.id)
                    DetailField(label: "State", value: event.displayState)
                    DetailField(label: "Category", value: event.category)
                    DetailField(label: "Timezone", value: event.timezone)
                }
            }
            GroupBox("Schedule") {
                VStack(spacing: 12) {
                    DetailField(label: "Mode", value: event.mode)
                    DetailField(label: "Schedule", value: event.scheduleLabel)
                    DetailField(label: "Start Date", value: event.startDate)
                    DetailField(label: "Next Due", value: event.nextDueDate)
                    DetailField(label: "Last Completed", value: event.lastCompletedAt.isEmpty ? "—" : event.lastCompletedAt)
                    DetailField(label: "Calendar", value: event.calendarEnabled ? event.calendarName : "Off")
                }
            }
            if !event.notes.isEmpty {
                GroupBox("Notes") {
                    DetailField(label: "Notes", value: event.notes)
                }
            }
        } else {
            ContentUnavailableView("No Item Selected", systemImage: "square.and.pencil", description: Text("Select an item from the table or click New Item."))
        }
    }

    private func summaryCard(event: TrackerEvent) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                StateBadge(event: event)
                DuePill(days: event.dueInDays)
                if event.calendarEnabled {
                    CapsuleLabel(text: event.calendarName, tint: .blue)
                } else {
                    CapsuleLabel(text: "Calendar Off", tint: .gray)
                }
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 170, maximum: 320), spacing: 12)], alignment: .leading, spacing: 12) {
                SummaryMetric(title: "Next Due", value: event.nextDueDate)
                SummaryMetric(title: "Last Completed", value: event.lastCompletedAt.isEmpty ? "—" : event.lastCompletedAt)
                SummaryMetric(title: "Schedule", value: event.scheduleLabel)
                SummaryMetric(title: "Timezone", value: event.timezone)
            }
        }
        .padding(16)
        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    @ViewBuilder
    private var editForm: some View {
        if store.draft != nil {
            let draft = Binding<ItemDraft>(
                get: { store.draft! },
                set: { store.draft = $0 }
            )
            VStack(alignment: .leading, spacing: 14) {
                DisclosureGroup("Paste Import", isExpanded: $store.isImportExpanded) {
                    VStack(alignment: .leading, spacing: 8) {
                        TextEditor(text: $store.pasteImportText)
                            .font(.body.monospaced())
                            .frame(minHeight: 160)
                            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.secondary.opacity(0.2)))
                        Button("Parse and Fill Form") {
                            store.parseImport()
                        }
                    }
                    .padding(.top, 8)
                }

                GroupBox("基本信息") {
                    FormFields.basic(draft: draft)
                }
                GroupBox("周期规则") {
                    FormFields.schedule(draft: draft)
                }
                GroupBox("提醒设置") {
                    FormFields.reminders(draft: draft)
                }
                GroupBox("同步设置") {
                    FormFields.calendar(draft: draft)
                }
                HStack {
                    Button("Save") { store.saveDraft() }
                        .keyboardShortcut(.defaultAction)
                    Button("Cancel", role: .cancel) { store.cancelEditing() }
                }
            }
        } else {
            EmptyView()
        }
    }

    private var titleText: String {
        switch store.detailMode {
        case .create:
            return "New Item"
        case .edit:
            return "Edit Item"
        case .view:
            return store.selectedItem?.title ?? "Item Detail"
        case .empty:
            return "Item Detail"
        }
    }

    private var subtitleText: String {
        switch store.detailMode {
        case .create:
            return "Create a new recurring item."
        case .edit:
            return "Edit the selected item."
        case .view:
            return "Database-style detail panel."
        case .empty:
            return "Select an item from the table."
        }
    }
}

enum FormFields {
    static func basic(draft: Binding<ItemDraft>) -> some View {
        VStack(alignment: .leading) {
            TextField("Title", text: draft.title)
            TextField("Category", text: draft.category)
            TextField("Timezone", text: draft.timezone)
            TextField("Notes", text: draft.notes, axis: .vertical)
                .lineLimit(4...8)
        }
    }

    static func schedule(draft: Binding<ItemDraft>) -> some View {
        VStack(alignment: .leading) {
            Picker("Mode", selection: draft.mode) {
                Text("rolling").tag("rolling")
                Text("fixed").tag("fixed")
            }
            Picker("Schedule Type", selection: draft.scheduleType) {
                Text("every_n_days").tag("every_n_days")
                Text("monthly").tag("monthly")
                Text("yearly").tag("yearly")
            }
            Stepper("Schedule Interval: \(draft.wrappedValue.scheduleInterval)", value: draft.scheduleInterval, in: 1...9999)
            TextField("Start Date (YYYY-MM-DD)", text: draft.startDate)
            Toggle("Manual Next Due Override", isOn: draft.manualDueOverride)
            if draft.wrappedValue.manualDueOverride {
                TextField("Next Due Date (YYYY-MM-DD)", text: draft.nextDueDate)
            } else {
                Text("Next due is auto-calculated by the tracker backend.")
                    .foregroundStyle(.secondary)
                    .font(.caption)
            }
        }
    }

    static func reminders(draft: Binding<ItemDraft>) -> some View {
        VStack(alignment: .leading) {
            Toggle("All-day event", isOn: draft.allDay)
            if !draft.wrappedValue.allDay {
                TextField("Time (HH:MM)", text: draft.eventTime)
            }
            TextField("Reminder Offsets", text: draft.reminderOffsets)
        }
    }

    static func calendar(draft: Binding<ItemDraft>) -> some View {
        VStack(alignment: .leading) {
            Toggle("Sync to Calendar", isOn: draft.calendarEnabled)
            if draft.wrappedValue.calendarEnabled {
                TextField("Calendar Name", text: draft.calendarName)
            }
            Picker("Status", selection: draft.status) {
                Text("in_progress").tag("in_progress")
                Text("paused").tag("paused")
            }
        }
    }
}

struct HistoryDetailView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("History Detail")
                    .font(.title2.weight(.semibold))
                if let entry = store.selectedHistoryEntry {
                    DetailField(label: "Timestamp", value: entry.ts)
                    DetailField(label: "Action", value: entry.action)
                    DetailField(label: "Event ID", value: entry.eventId ?? "—")
                    DetailField(label: "Next Due", value: entry.nextDueDate ?? "—")
                    if let completedOn = entry.completedOn {
                        DetailField(label: "Completed On", value: completedOn)
                    }
                    if let detail = entry.detail {
                        DetailField(label: "Detail", value: detail)
                    }
                } else {
                    ContentUnavailableView("No History Row Selected", systemImage: "clock.arrow.circlepath", description: Text("Select a log row from the table."))
                }
            }
            .padding(20)
        }
    }
}

struct TrashDetailView: View {
    @EnvironmentObject private var store: TrackerStore

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Trash Detail")
                    .font(.title2.weight(.semibold))
                if let event = store.selectedTrashItem {
                    DetailField(label: "Title", value: event.title)
                    DetailField(label: "Category", value: event.category)
                    DetailField(label: "Deleted From", value: (event.deletedFromStatus?.isEmpty == false ? event.deletedFromStatus! : "paused"))
                    DetailField(label: "Next Due", value: event.nextDueDate)
                    DetailField(label: "Last Completed", value: event.lastCompletedAt.isEmpty ? "—" : event.lastCompletedAt)
                    HStack {
                        Button("Restore") {
                            store.restoreTrashItem()
                        }
                        Button("Delete Permanently", role: .destructive) {
                            store.permanentlyDeleteTrashItem()
                        }
                    }
                } else {
                    ContentUnavailableView("No Trash Item Selected", systemImage: "trash", description: Text("Select a deleted item from the table."))
                }
            }
            .padding(20)
        }
    }
}

struct StateBadge: View {
    let event: TrackerEvent

    var body: some View {
        CapsuleLabel(text: event.displayState, tint: tint)
    }

    private var tint: Color {
        if event.isDeleted { return .gray }
        if event.isPaused { return .orange }
        if event.isCompletedRound { return .green }
        return event.dueInDays <= 7 ? .red : .blue
    }
}

struct DuePill: View {
    let days: Int

    var body: some View {
        let tint: Color = days < 0 ? .red : (days <= 7 ? .orange : .secondary)
        let label = days < 0 ? "Overdue \(abs(days))d" : "Due in \(days)d"
        return CapsuleLabel(text: label, tint: tint)
    }
}

struct CapsuleLabel: View {
    let text: String
    let tint: Color

    var body: some View {
        Text(text)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(tint.opacity(0.18), in: Capsule())
            .foregroundStyle(tint)
    }
}

struct SummaryMetric: View {
    let title: String
    let value: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(value)
                .font(.headline)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct StatTile: View {
    let title: String
    let value: String
    let tint: Color

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(value)
                .font(.headline)
                .foregroundStyle(tint)
        }
        .frame(minWidth: 92, alignment: .leading)
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(.quaternary.opacity(0.3), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }
}

struct DetailField: View {
    let label: String
    let value: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(value)
                .textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
