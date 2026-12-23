import Foundation

/// The language and units the server sends this TV with its config (bundle
/// `language`, backend core/locale.py `screen_language`; the Android TV app's
/// Language.kt `ScreenLanguage`). `locale` "auto" is the device's own
/// language; empty, a server too old to say. Where the house chose a unit its
/// `*FollowsLanguage` is false and the unit is the house's.
struct ScreenLanguage: Equatable {
    var locale = ""
    var temperatureUnit = "F"
    var distanceUnit = "mi"
    var hour12 = true
    var unitsFollowLanguage = true
    var distanceFollowsLanguage = true
    var hour12FollowsLanguage = true

    init() {}

    init(_ j: J) {
        locale = j["locale"].str
        temperatureUnit = j["temperature_unit"].string ?? "F"
        distanceUnit = j["distance_unit"].string ?? "mi"
        hour12 = j["hour12"].bool ?? true
        unitsFollowLanguage = j["units_follow_language"].bool ?? true
        distanceFollowsLanguage = j["distance_follows_language"].bool ?? true
        hour12FollowsLanguage = j["hour12_follows_language"].bool ?? true
    }
}

/// What this TV reads its numbers in: °F or °C, miles or kilometers, a 12- or 24-hour clock.
struct Units: Equatable {
    var temperature: String
    var distance: String
    var hour12: Bool
    /// Homeframe's own weather's units (backend standalone/weather.py): imperial where it is °F.
    var weather: String { temperature == "F" ? "imperial" : "metric" }
}

/// Which units, worked out as the server and the Android TV app do (core/locale.py,
/// Language.kt `Lang`), so an Apple TV left to its own language gives the units the
/// walls would: Fahrenheit in the US, Celsius in Germany.
enum UnitsLogic {
    private static let fahrenheitRegions: Set<String> = ["US", "LR", "MM", "BS", "BZ", "KY", "PW", "FM", "MH", "PR", "GU", "VI", "AS"]
    private static let twelveHourRegions: Set<String> = ["US", "CA", "AU", "NZ", "PH", "IN", "EG", "SA", "PK", "BD", "MX", "CO"]
    private static let milesRegions: Set<String> = ["US", "GB", "LR", "MM", "PR", "GU", "VI", "AS"]
    private static let twelveHourLanguages: Set<String> = ["ar"]

    /// The language tag the server chose; "" follows the device ("auto", or a server too old to say).
    static func tag(_ lang: ScreenLanguage) -> String {
        let tag = lang.locale.trimmingCharacters(in: .whitespaces)
        return tag == "auto" ? "" : tag
    }

    /// The locale the units come from: the chosen one, else the device's.
    static func locale(_ lang: ScreenLanguage, device: Locale = .current) -> Locale {
        let tag = tag(lang)
        return tag.isEmpty ? device : Locale(identifier: tag)
    }

    /// The tag's region; nil for a bare "en" (read as the US), "XX" for another bare language.
    static func region(_ locale: Locale) -> String? {
        if let code = locale.region?.identifier, code.count == 2 { return code.uppercased() }
        return locale.language.languageCode?.identifier == "en" ? nil : "XX"
    }

    /// The units this TV reads in `locale`: the house's where it chose them, else the language's.
    static func units(_ lang: ScreenLanguage, locale: Locale) -> Units {
        let region = region(locale)
        let temperature = !lang.unitsFollowLanguage ? lang.temperatureUnit
            : (region == nil || fahrenheitRegions.contains(region!)) ? "F" : "C"
        let distance = !lang.distanceFollowsLanguage ? lang.distanceUnit
            : region == "GB" ? "km" : (region == nil || milesRegions.contains(region!)) ? "mi" : "km"
        let hour12: Bool
        if !lang.hour12FollowsLanguage {
            hour12 = lang.hour12
        } else if region == "XX" {
            hour12 = twelveHourLanguages.contains(locale.language.languageCode?.identifier ?? "")
        } else {
            hour12 = region == nil || twelveHourRegions.contains(region!)
        }
        return Units(temperature: temperature, distance: distance, hour12: hour12)
    }
}

/// Homeframe's own weather in this TV's units (Language.kt `WeatherUnits`): the
/// server fetches it once in the house's units, and when neither the weather's
/// place nor the house chose them its state says so (`units_follow_language`);
/// a TV in another language converts it here, as the walls do (frontend
/// core/weather-units.js). Home Assistant's own weather never carries the flag.
enum WeatherUnits {
    static let follows = "units_follow_language"
    private static let mph = 1.609344

    /// "metric" or "imperial" from a state's temperature unit label, else nil.
    static func unitsOf(_ label: Any?) -> String? {
        switch label as? String {
        case "°F": return "imperial"
        case "°C": return "metric"
        default: return nil
        }
    }

    private static func round1(_ v: Double) -> Double { (v * 10).rounded() / 10 }

    static func temperature(_ v: Double?, from: String, to: String) -> Double? {
        guard let v, from != to else { return v }
        return to == "imperial" ? round1(v * 9 / 5 + 32) : round1((v - 32) * 5 / 9)
    }

    static func speed(_ v: Double?, from: String, to: String) -> Double? {
        guard let v, from != to else { return v }
        return to == "imperial" ? round1(v / mph) : round1(v * mph)
    }

    static func speedLabel(_ units: String) -> String { units == "imperial" ? "mph" : "km/h" }

    private static func point(_ p: ForecastPoint, from: String, to: String) -> ForecastPoint {
        var out = p
        out.high = temperature(p.high, from: from, to: to)
        out.low = temperature(p.low, from: from, to: to)
        return out
    }

    /// `w` (read in `from` units) in `to` units; the same weather when they match.
    static func convert(_ w: Weather, from: String, to: String) -> Weather {
        let known: Set<String> = ["metric", "imperial"]
        guard from != to, known.contains(from), known.contains(to) else { return w }
        var out = w
        out.temp = temperature(w.temp, from: from, to: to)
        out.wind = speed(w.wind, from: from, to: to)
        out.windUnit = w.windUnit.isEmpty ? "" : speedLabel(to)
        out.today = w.today.map { point($0, from: from, to: to) }
        out.hours = w.hours.map { point($0, from: from, to: to) }
        return out
    }

    /// The weather as this TV reads it: converted when the state's units follow the language.
    static func forScreen(_ w: Weather, attrs: [String: Any]?, to: String) -> Weather {
        let flag = attrs?[follows]
        let followsLanguage = (flag as? Bool) == true || (flag as? String) == "true"
        guard followsLanguage, let from = unitsOf(attrs?["temperature_unit"]) else { return w }
        return convert(w, from: from, to: to)
    }
}
