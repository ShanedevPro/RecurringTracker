import Foundation

enum TrackerSection: String, CaseIterable, Identifiable {
    case items = "事项"
    case history = "历史"
    case trash = "垃圾箱"

    var id: String { rawValue }
}

enum DetailMode: Equatable {
    case empty
    case view
    case edit
    case create
}

struct TrackerSnapshot: Decodable {
    let events: [TrackerEvent]
    let history: [HistoryEntry]
    let sync: [String: CalendarSyncState]
    let defaults: ItemDefaults
}

struct TrackerEvent: Identifiable, Decodable, Hashable {
    struct Schedule: Decodable, Hashable {
        let type: String
        let interval: Int
    }

    let id: String
    let title: String
    let category: String
    let notes: String
    let timezone: String
    let mode: String
    let schedule: Schedule
    let startDate: String
    let nextDueDate: String
    let manualDueOverride: Bool
    let allDay: Bool
    let time: String
    let reminderOffsets: [Int]
    let calendarEnabled: Bool
    let calendarName: String
    let lastCompletedAt: String
    let status: String
    let completionState: String
    let deletedFromStatus: String?

    enum CodingKeys: String, CodingKey {
        case id
        case title
        case category
        case notes
        case timezone
        case mode
        case schedule
        case startDate = "start_date"
        case nextDueDate = "next_due_date"
        case manualDueOverride = "manual_due_override"
        case allDay = "all_day"
        case time
        case reminderOffsets = "reminder_offsets"
        case calendarEnabled = "calendar_enabled"
        case calendarName = "calendar_name"
        case lastCompletedAt = "last_completed_at"
        case status
        case completionState = "completion_state"
        case deletedFromStatus = "deleted_from_status"
    }

    var displayState: String {
        switch status {
        case "deleted":
            return "已删除"
        case "paused":
            return completionState == "completed_pending_reset" ? "暂停 / 本轮已完成" : "暂停"
        default:
            return completionState == "completed_pending_reset" ? "进行中 / 本轮已完成" : "进行中"
        }
    }

    var scheduleLabel: String {
        "\(schedule.type) / \(schedule.interval)"
    }

    var calendarLabel: String {
        calendarEnabled ? "On" : "Off"
    }

    var dueInDays: Int {
        guard let dueDate = DateFormatter.yyyyMMdd.date(from: nextDueDate) else { return 0 }
        return Calendar.current.dateComponents([.day], from: Calendar.current.startOfDay(for: .now), to: dueDate).day ?? 0
    }

    var isDeleted: Bool { status == "deleted" }
    var isPaused: Bool { status == "paused" }
    var isCompletedRound: Bool { completionState == "completed_pending_reset" }
}

struct CalendarSyncState: Decodable {
    let calendarName: String
    let updatedAt: String
    let scheduledEventIds: [String]
    let completionEventIds: [String]

    enum CodingKeys: String, CodingKey {
        case calendarName = "calendar_name"
        case updatedAt = "updated_at"
        case scheduledEventIds = "scheduled_event_ids"
        case completionEventIds = "completion_event_ids"
    }
}

struct HistoryEntry: Identifiable, Decodable, Hashable {
    let id = UUID()
    let ts: String
    let action: String
    let eventId: String?
    let nextDueDate: String?
    let completedOn: String?
    let detail: String?
    let count: Int?

    enum CodingKeys: String, CodingKey {
        case ts
        case action
        case eventId = "event_id"
        case nextDueDate = "next_due_date"
        case completedOn = "completed_on"
        case detail
        case count
    }
}

struct ItemDefaults: Decodable {
    let title: String
    let category: String
    let notes: String
    let timezone: String
    let mode: String
    let scheduleType: String
    let scheduleInterval: Int
    let startDate: String
    let nextDueDate: String
    let manualDueOverride: Bool
    let allDay: Bool
    let eventTime: String
    let reminderOffsets: String
    let calendarEnabled: Bool
    let calendarName: String
    let status: String
    let lastCompletedAt: String
    let completionState: String

    enum CodingKeys: String, CodingKey {
        case title
        case category
        case notes
        case timezone
        case mode
        case scheduleType = "schedule_type"
        case scheduleInterval = "schedule_interval"
        case startDate = "start_date"
        case nextDueDate = "next_due_date"
        case manualDueOverride = "manual_due_override"
        case allDay = "all_day"
        case eventTime = "event_time"
        case reminderOffsets = "reminder_offsets"
        case calendarEnabled = "calendar_enabled"
        case calendarName = "calendar_name"
        case status
        case lastCompletedAt = "last_completed_at"
        case completionState = "completion_state"
    }
}

struct ItemDraft: Codable {
    var title: String
    var category: String
    var notes: String
    var timezone: String
    var mode: String
    var scheduleType: String
    var scheduleInterval: Int
    var startDate: String
    var nextDueDate: String
    var manualDueOverride: Bool
    var allDay: Bool
    var eventTime: String
    var reminderOffsets: String
    var calendarEnabled: Bool
    var calendarName: String
    var status: String

    enum CodingKeys: String, CodingKey {
        case title
        case category
        case notes
        case timezone
        case mode
        case scheduleType = "schedule_type"
        case scheduleInterval = "schedule_interval"
        case startDate = "start_date"
        case nextDueDate = "next_due_date"
        case manualDueOverride = "manual_due_override"
        case allDay = "all_day"
        case eventTime = "event_time"
        case reminderOffsets = "reminder_offsets"
        case calendarEnabled = "calendar_enabled"
        case calendarName = "calendar_name"
        case status
    }

    init(defaults: ItemDefaults) {
        title = defaults.title
        category = defaults.category
        notes = defaults.notes
        timezone = defaults.timezone
        mode = defaults.mode
        scheduleType = defaults.scheduleType
        scheduleInterval = defaults.scheduleInterval
        startDate = defaults.startDate
        nextDueDate = defaults.nextDueDate
        manualDueOverride = defaults.manualDueOverride
        allDay = defaults.allDay
        eventTime = defaults.eventTime
        reminderOffsets = defaults.reminderOffsets
        calendarEnabled = defaults.calendarEnabled
        calendarName = defaults.calendarName
        status = defaults.status
    }

    init(event: TrackerEvent) {
        title = event.title
        category = event.category
        notes = event.notes
        timezone = event.timezone
        mode = event.mode
        scheduleType = event.schedule.type
        scheduleInterval = event.schedule.interval
        startDate = event.startDate
        nextDueDate = event.nextDueDate
        manualDueOverride = event.manualDueOverride
        allDay = event.allDay
        eventTime = event.time
        reminderOffsets = event.reminderOffsets.map(String.init).joined(separator: ",")
        calendarEnabled = event.calendarEnabled
        calendarName = event.calendarName
        status = event.status == "deleted" ? "paused" : event.status
    }
}

enum ItemAction: String, CaseIterable, Identifiable {
    case edit = "Edit"
    case complete = "Complete"
    case startNextRound = "Start Next Round"
    case delete = "Delete"
    case sync = "Sync to Calendar"
    case clearCalendar = "Clear Calendar"

    var id: String { rawValue }
}

extension DateFormatter {
    static let yyyyMMdd: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = .current
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }()
}
