package app.homeframe.tv

import java.io.File
import java.util.Locale
import javax.xml.parsers.DocumentBuilderFactory
import org.w3c.dom.Element

/**
 * The app's words as a TV in [tag] reads them (#74), for the unit tests: res/values[-tag]/strings.xml
 * read the way Android reads it, the English file under a language's missing words. The tests pin
 * the words the TV shows, not a copy of them.
 */
class ResWords(private val tag: String = "") : Say {
    private class Catalog(val strings: Map<String, String>, val plurals: Map<String, Map<String, String>>, val arrays: Map<String, List<String>>)

    private val own = if (tag.isEmpty()) null else read("values-$tag")
    private val base = read("values")
    private val locale = if (tag.isEmpty()) Locale.US else Locale.forLanguageTag(tag)

    private fun nameOf(kind: Class<*>, id: Int): String =
        kind.fields.first { it.type == Int::class.javaPrimitiveType && it.getInt(null) == id }.name

    override fun s(id: Int, vararg args: Any): String {
        val name = nameOf(R.string::class.java, id)
        val text = own?.strings?.get(name) ?: base.strings[name] ?: error("no string $name")
        return if (args.isEmpty()) text else String.format(locale, text, *args)
    }

    override fun n(id: Int, count: Int, vararg args: Any): String {
        val name = nameOf(R.plurals::class.java, id)
        val forms = own?.plurals?.get(name) ?: base.plurals[name] ?: error("no plurals $name")
        val text = forms[quantity(count)] ?: forms.getValue("other")
        return String.format(locale, text, *args)
    }

    override fun list(id: Int): List<String> {
        val name = nameOf(R.array::class.java, id)
        return own?.arrays?.get(name) ?: base.arrays[name] ?: error("no array $name")
    }

    /** CLDR's plural category for [n] in English or Arabic, the two languages the app's tests read. */
    private fun quantity(n: Int): String = if (locale.language == "ar") {
        val m = n % 100
        when { n == 0 -> "zero"; n == 1 -> "one"; n == 2 -> "two"; m in 3..10 -> "few"; m in 11..99 -> "many"; else -> "other" }
    } else if (n == 1) "one" else "other"

    private companion object {
        fun res(folder: String): File = listOf(File("src/main/res/$folder/strings.xml"), File("app/src/main/res/$folder/strings.xml"))
            .first { it.exists() }

        /** Android's own reading of a resource string: outer quotes kept literal inside, backslash escapes undone. */
        fun unescape(raw: String): String {
            val t = raw.trim()
            val quoted = t.length >= 2 && t.startsWith('"') && t.endsWith('"')
            val body = if (quoted) t.substring(1, t.length - 1) else t.replace(Regex("\\s+"), " ")
            return body.replace("\\'", "'").replace("\\\"", "\"").replace("\\n", "\n").replace("\\@", "@").replace("\\?", "?")
        }

        fun read(folder: String): Catalog {
            val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(res(folder))
            fun all(tag: String) = doc.getElementsByTagName(tag).let { l -> (0 until l.length).map { l.item(it) as Element } }
            fun items(e: Element) = e.getElementsByTagName("item").let { l -> (0 until l.length).map { l.item(it) as Element } }
            return Catalog(
                all("string").associate { it.getAttribute("name") to unescape(it.textContent) },
                all("plurals").associate { p -> p.getAttribute("name") to items(p).associate { it.getAttribute("quantity") to unescape(it.textContent) } },
                all("string-array").associate { a -> a.getAttribute("name") to items(a).map { unescape(it.textContent) } },
            )
        }
    }
}
