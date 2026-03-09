#!/usr/bin/env swift
import EventKit
import Foundation

struct Payload: Decodable {
    struct Entry: Decodable {
        let title: String
        let url: String
        let notes: String
        let date: String
        let offset: Int
        let kind: String
    }

    let action: String
    let eventId: String
    let calendarName: String
    let allDay: Bool
    let time: String
    let nextDueDate: String
    let scheduledEntries: [Entry]
    let completionEntry: Entry?
    let existingScheduledEventIds: [String]
    let existingCompletionEventIds: [String]
}

struct Response: Encodable {
    let status: String
    let scheduledEventIds: [String]
    let completionEventIds: [String]
    let message: String
}

enum BridgeError: LocalizedError {
    case invalidArguments
    case invalidPayload(String)
    case permissionDenied
    case calendarSourceUnavailable

    var errorDescription: String? {
        switch self {
        case .invalidArguments:
            return "Usage: calendar_sync.swift <payload.json>"
        case .invalidPayload(let message):
            return message
        case .permissionDenied:
            return "Calendar permission was denied."
        case .calendarSourceUnavailable:
            return "No writable Calendar source is available."
        }
    }
}

func parseDate(_ value: String) throws -> Date {
    let formatter = DateFormatter()
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.timeZone = TimeZone.current
    formatter.dateFormat = "yyyy-MM-dd"
    guard let date = formatter.date(from: value) else {
        throw BridgeError.invalidPayload("Invalid date: \(value)")
    }
    return date
}

func parseTime(_ value: String) throws -> (hour: Int, minute: Int)? {
    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
    if trimmed.isEmpty {
        return nil
    }
    let parts = trimmed.split(separator: ":")
    guard parts.count == 2,
          let hour = Int(parts[0]),
          let minute = Int(parts[1]),
          (0..<24).contains(hour),
          (0..<60).contains(minute) else {
        throw BridgeError.invalidPayload("Invalid time: \(value)")
    }
    return (hour, minute)
}

func requestCalendarAccess(store: EKEventStore) throws {
    let semaphore = DispatchSemaphore(value: 0)
    var granted = false
    var requestError: Error?

    if #available(macOS 14.0, *) {
        store.requestFullAccessToEvents { allowed, error in
            granted = allowed
            requestError = error
            semaphore.signal()
        }
    } else {
        store.requestAccess(to: .event) { allowed, error in
            granted = allowed
            requestError = error
            semaphore.signal()
        }
    }

    semaphore.wait()
    if let requestError {
        throw requestError
    }
    if !granted {
        throw BridgeError.permissionDenied
    }
}

func selectCalendarSource(store: EKEventStore) -> EKSource? {
    if let source = store.defaultCalendarForNewEvents?.source {
        return source
    }
    let preferredTypes: [EKSourceType] = [.local, .calDAV, .exchange]
    for type in preferredTypes {
        if let source = store.sources.first(where: { $0.sourceType == type }) {
            return source
        }
    }
    return store.sources.first
}

func findOrCreateCalendar(store: EKEventStore, title: String) throws -> EKCalendar {
    if let existing = store.calendars(for: .event).first(where: { $0.title == title }) {
        return existing
    }

    guard let source = selectCalendarSource(store: store) else {
        throw BridgeError.calendarSourceUnavailable
    }

    let calendar = EKCalendar(for: .event, eventStore: store)
    calendar.title = title
    calendar.source = source
    try store.saveCalendar(calendar, commit: true)
    return calendar
}

func eventRangeAnchor(from payload: Payload) throws -> Date {
    try parseDate(payload.nextDueDate)
}

func eventDates(for entry: Payload.Entry, payload: Payload) throws -> (Date, Date) {
    let day = try parseDate(entry.date)
    if payload.allDay {
        let start = Calendar.current.startOfDay(for: day)
        let end = Calendar.current.date(byAdding: .day, value: 1, to: start) ?? start.addingTimeInterval(86400)
        return (start, end)
    }

    let timeParts = try parseTime(payload.time) ?? (9, 0)
    var components = Calendar.current.dateComponents([.year, .month, .day], from: day)
    components.hour = timeParts.0
    components.minute = timeParts.1
    components.second = 0
    let start = Calendar.current.date(from: components) ?? day
    let end = Calendar.current.date(byAdding: .hour, value: 1, to: start) ?? start.addingTimeInterval(3600)
    return (start, end)
}

func createEvent(store: EKEventStore, payload: Payload, calendar: EKCalendar, entry: Payload.Entry) throws -> String? {
    let event = EKEvent(eventStore: store)
    event.calendar = calendar
    event.title = entry.title
    event.notes = entry.notes
    event.url = URL(string: entry.url)
    event.isAllDay = payload.allDay
    let (startDate, endDate) = try eventDates(for: entry, payload: payload)
    event.startDate = startDate
    event.endDate = endDate
    try store.save(event, span: .thisEvent, commit: false)
    return event.eventIdentifier
}

func removeEventIdentifiers(_ identifiers: [String], store: EKEventStore) throws {
    for identifier in identifiers {
        if let event = store.event(withIdentifier: identifier) {
            try store.remove(event, span: .thisEvent, commit: false)
        }
    }
}

func removeEventsWithPrefix(_ prefix: String, store: EKEventStore, calendar: EKCalendar, anchor: Date) throws {
    let start = Calendar.current.date(byAdding: .day, value: -3650, to: anchor) ?? anchor
    let end = Calendar.current.date(byAdding: .day, value: 3650, to: anchor) ?? anchor
    let predicate = store.predicateForEvents(withStart: start, end: end, calendars: [calendar])
    let duplicates = store.events(matching: predicate).filter { event in
        (event.url?.absoluteString ?? "").hasPrefix(prefix)
    }
    for duplicate in duplicates {
        try store.remove(duplicate, span: .thisEvent, commit: false)
    }
}

func removeEventWithExactURL(_ url: String, store: EKEventStore, calendar: EKCalendar, anchor: Date) throws {
    let start = Calendar.current.date(byAdding: .day, value: -7, to: anchor) ?? anchor
    let end = Calendar.current.date(byAdding: .day, value: 7, to: anchor) ?? anchor
    let predicate = store.predicateForEvents(withStart: start, end: end, calendars: [calendar])
    let matches = store.events(matching: predicate).filter { event in
        (event.url?.absoluteString ?? "") == url
    }
    for match in matches {
        try store.remove(match, span: .thisEvent, commit: false)
    }
}

func validExistingCompletionIds(_ identifiers: [String], store: EKEventStore) -> [String] {
    identifiers.filter { store.event(withIdentifier: $0) != nil }
}

func markerPrefixes(eventId: String, bucket: String) -> [String] {
    [
        "recurringtracker://recurring/\(eventId)/\(bucket)/",
        "macmanager://recurring/\(eventId)/\(bucket)/",
    ]
}

func exactMarkerURLs(eventId: String, completedOn: String) -> [String] {
    [
        "recurringtracker://recurring/\(eventId)/completed/\(completedOn)",
        "macmanager://recurring/\(eventId)/completed/\(completedOn)",
    ]
}

func removeExistingEvents(store: EKEventStore, payload: Payload, calendar: EKCalendar) throws {
    let scheduledPrefixes = markerPrefixes(eventId: payload.eventId, bucket: "scheduled")
    let completionPrefixes = markerPrefixes(eventId: payload.eventId, bucket: "completed")
    let anchor = try eventRangeAnchor(from: payload)

    try removeEventIdentifiers(payload.existingScheduledEventIds, store: store)

    switch payload.action {
    case "sync":
        for scheduledPrefix in scheduledPrefixes {
            try removeEventsWithPrefix(scheduledPrefix, store: store, calendar: calendar, anchor: anchor)
        }
    case "complete":
        for scheduledPrefix in scheduledPrefixes {
            try removeEventsWithPrefix(scheduledPrefix, store: store, calendar: calendar, anchor: anchor)
        }
        if let completionEntry = payload.completionEntry {
            let completionAnchor = try parseDate(completionEntry.date)
            for completionURL in exactMarkerURLs(eventId: payload.eventId, completedOn: completionEntry.date) {
                try removeEventWithExactURL(completionURL, store: store, calendar: calendar, anchor: completionAnchor)
            }
        }
    case "clear":
        try removeEventIdentifiers(payload.existingCompletionEventIds, store: store)
        for scheduledPrefix in scheduledPrefixes {
            try removeEventsWithPrefix(scheduledPrefix, store: store, calendar: calendar, anchor: anchor)
        }
        for completionPrefix in completionPrefixes {
            try removeEventsWithPrefix(completionPrefix, store: store, calendar: calendar, anchor: anchor)
        }
    default:
        throw BridgeError.invalidPayload("Unsupported action: \(payload.action)")
    }
}

func createScheduledEvents(store: EKEventStore, payload: Payload, calendar: EKCalendar) throws -> [String] {
    var identifiers: [String] = []
    for entry in payload.scheduledEntries {
        if let identifier = try createEvent(store: store, payload: payload, calendar: calendar, entry: entry) {
            identifiers.append(identifier)
        }
    }
    return identifiers
}

func main() throws {
    guard CommandLine.arguments.count == 2 else {
        throw BridgeError.invalidArguments
    }

    let payloadURL = URL(fileURLWithPath: CommandLine.arguments[1])
    let data = try Data(contentsOf: payloadURL)
    let payload = try JSONDecoder().decode(Payload.self, from: data)

    let store = EKEventStore()
    try requestCalendarAccess(store: store)
    let calendar = try findOrCreateCalendar(store: store, title: payload.calendarName)

    try removeExistingEvents(store: store, payload: payload, calendar: calendar)

    let response: Response
    switch payload.action {
    case "clear":
        try store.commit()
        response = Response(status: "ok", scheduledEventIds: [], completionEventIds: [], message: "Cleared Calendar events.")
    case "sync":
        let scheduledIds = try createScheduledEvents(store: store, payload: payload, calendar: calendar)
        try store.commit()
        response = Response(
            status: "ok",
            scheduledEventIds: scheduledIds,
            completionEventIds: validExistingCompletionIds(payload.existingCompletionEventIds, store: store),
            message: "Synced \(scheduledIds.count) scheduled Calendar event(s)."
        )
    case "complete":
        let scheduledIds = try createScheduledEvents(store: store, payload: payload, calendar: calendar)
        var completionIds = validExistingCompletionIds(payload.existingCompletionEventIds, store: store)
        if let completionEntry = payload.completionEntry,
           let identifier = try createEvent(store: store, payload: payload, calendar: calendar, entry: completionEntry) {
            completionIds.append(identifier)
        }
        try store.commit()
        response = Response(
            status: "ok",
            scheduledEventIds: scheduledIds,
            completionEventIds: completionIds,
            message: "Recorded completion and synced next scheduled Calendar event(s)."
        )
    default:
        throw BridgeError.invalidPayload("Unsupported action: \(payload.action)")
    }

    let encoded = try JSONEncoder().encode(response)
    FileHandle.standardOutput.write(encoded)
    FileHandle.standardOutput.write(Data("\n".utf8))
}

do {
    try main()
} catch {
    FileHandle.standardError.write(Data(((error as NSError).localizedDescription + "\n").utf8))
    exit(1)
}
