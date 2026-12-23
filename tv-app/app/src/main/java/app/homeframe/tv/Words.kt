package app.homeframe.tv

import android.content.Context

/**
 * How the app's logic that has no Context of its own (InfoPanel's lines, the morning and night
 * notes) reads its words (#74): the app's resources in the TV's language. A unit test sets its own
 * [Say] that reads the strings.xml files, so the tests pin the words the TV shows.
 */
interface Say {
    fun s(id: Int, vararg args: Any): String
    fun n(id: Int, count: Int, vararg args: Any): String
    fun list(id: Int): List<String>
}

object Words {
    private var cache: Pair<String, Context>? = null

    /** The app's context in its language (Android 12 and older: [AppLanguage.wrap]), kept while the language holds. */
    private fun ctx(): Context {
        val app = Repo.appContext
        val tag = AppLanguage.saved(app)
        cache?.let { (t, c) -> if (t == tag) return c }
        return AppLanguage.wrap(app).also { cache = tag to it }
    }

    @Volatile var say: Say = object : Say {
        override fun s(id: Int, vararg args: Any) = ctx().getString(id, *args)
        override fun n(id: Int, count: Int, vararg args: Any) = ctx().resources.getQuantityString(id, count, *args)
        override fun list(id: Int) = ctx().resources.getStringArray(id).toList()
    }
}
