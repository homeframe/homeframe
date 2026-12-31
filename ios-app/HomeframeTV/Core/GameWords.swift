import Foundation

/// The games' words on the shared screen (#355), by the web catalog's own ids
/// (frontend/src/i18n/<lang>/games.json), so a game reads the same on a wall
/// and on an Apple TV. They live in this app's String Catalog, copied from the
/// web catalogs: `{name}` places are filled in here, a count is the catalog's
/// plural (`%lld`), and a message that says something else for none has a
/// `.zero` id of its own (the web's `=0`). A word the catalog lacks shows its id.
enum GameWords {
    /// `key`'s words with its `{name}` places filled in.
    static func t(_ key: String, _ args: [String: String] = [:], bundle: Bundle = .main) -> String {
        fill(bundle.localizedString(forKey: key, value: nil, table: nil), args)
    }

    /// `key`'s words for `count` (its plural form), with its other places filled in.
    static func plural(_ key: String, _ count: Int, _ args: [String: String] = [:], bundle: Bundle = .main,
                       locale: Locale = .current) -> String {
        if count == 0, has(key + ".zero", bundle: bundle) { return t(key + ".zero", args, bundle: bundle) }
        let format = bundle.localizedString(forKey: key, value: nil, table: nil)
        return fill(String(format: format, locale: locale, count), args)
    }

    /// The catalog has words for `key`.
    static func has(_ key: String, bundle: Bundle = .main) -> Bool {
        bundle.localizedString(forKey: key, value: "\u{1}", table: nil) != "\u{1}"
    }

    static func fill(_ text: String, _ args: [String: String]) -> String {
        args.reduce(text) { $0.replacingOccurrences(of: "{\($1.key)}", with: $1.value) }
    }

    /// A number in this screen's digits.
    static func number(_ value: Int, grouping: Bool = true) -> String {
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = grouping
        return formatter.string(from: NSNumber(value: value)) ?? String(value)
    }
}
