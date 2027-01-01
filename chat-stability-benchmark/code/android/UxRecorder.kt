package ai.openclaw.app

import android.app.Activity
import android.app.Application
import android.content.ContentProvider
import android.content.ContentValues
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.ViewTreeObserver
import android.view.Window
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.roundToInt

/**
 * UX audit only, never part of a release: after every drawn frame it writes which texts are on screen and where,
 * in the line format of recorder.js, to files/ux.jsonl. Sizes are in dp, so analyze.py judges both the same way.
 * phone.py adds this file and its <provider> to the debug build.
 */
class UxRecorder : ContentProvider() {
  private class Seen(
    val region: String,
    val x: Int,
    val y: Int,
    val w: Int,
    val h: Int,
    val text: String,
  )

  private val roots = LinkedHashSet<ViewRootForTest>()
  private var last = HashMap<Int, Seen>()
  private var lastScroll = ""
  private var lastFocus: String? = null
  private var lastTitle: String? = null
  private var pending = false
  private val main = Handler(Looper.getMainLooper())
  private val writer = HandlerThread("ux-recorder").apply { start() }
  private val io = Handler(writer.looper)
  private val out by lazy { File(context!!.filesDir, "ux.jsonl").bufferedWriter() }
  private val density by lazy { context!!.resources.displayMetrics.density }

  override fun onCreate(): Boolean {
    ViewRootForTest.onViewCreatedCallback = { root ->
      roots += root
      root.view.addOnAttachStateChangeListener(
        object : android.view.View.OnAttachStateChangeListener {
          private val drawn = ViewTreeObserver.OnDrawListener { soon() }

          override fun onViewAttachedToWindow(v: android.view.View) = v.viewTreeObserver.addOnDrawListener(drawn)

          override fun onViewDetachedFromWindow(v: android.view.View) {
            roots -= root
            soon()
          }
        },
      )
    }
    (context!!.applicationContext as Application).registerActivityLifecycleCallbacks(
      object : Application.ActivityLifecycleCallbacks {
        override fun onActivityCreated(activity: Activity, state: Bundle?) {
          activity.window.callback = Inputs(activity.window.callback)
        }

        override fun onActivityStarted(activity: Activity) = Unit

        override fun onActivityResumed(activity: Activity) = emit("foc", "app to the front")

        override fun onActivityPaused(activity: Activity) = Unit

        override fun onActivityStopped(activity: Activity) = emit("foc", "app in the background")

        override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit

        override fun onActivityDestroyed(activity: Activity) = Unit
      },
    )
    val flush =
      object : Runnable {
        override fun run() {
          out.flush()
          io.postDelayed(this, 200)
        }
      }
    io.postDelayed(flush, 200)
    return true
  }

  /** What the person touches, before the app sees it. */
  private inner class Inputs(
    private val inner: Window.Callback,
  ) : Window.Callback by inner {
    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
      when (event.actionMasked) {
        MotionEvent.ACTION_DOWN -> emit("in", "touchstart", "${dp(event.x)},${dp(event.y)}")
        MotionEvent.ACTION_MOVE -> emit("in", "touchmove", "${dp(event.x)},${dp(event.y)}")
        MotionEvent.ACTION_UP -> emit("in", "pointerup", "${dp(event.x)},${dp(event.y)}")
      }
      return inner.dispatchTouchEvent(event)
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
      if (event.action == KeyEvent.ACTION_DOWN) {
        emit("in", "keydown", if (event.isPrintingKey || event.keyCode == KeyEvent.KEYCODE_SPACE) "char" else KeyEvent.keyCodeToString(event.keyCode))
      }
      return inner.dispatchKeyEvent(event)
    }
  }

  private fun dp(px: Float) = (px / density).roundToInt()

  private fun emit(vararg line: Any) {
    val row = JSONArray().put(line[0]).put(System.currentTimeMillis())
    line.drop(1).forEach { row.put(it) }
    io.post { out.appendLine(row.toString()) }
  }

  /** Once per drawn frame, after it: reading the tree while drawing would slow that frame down. */
  private fun soon() {
    if (pending || File(context!!.filesDir, "ux.off").exists()) return // off: frame times are measured (probe `sh`)
    pending = true
    main.postAtFrontOfQueue {
      pending = false
      sample()
    }
  }

  private fun sample() {
    val now = HashMap<Int, Seen>()
    var thread: Rect? = null
    var scroll = ""
    var focus = ""
    val shown = roots.filter { it.view.isAttachedToWindow && it.view.isShown }
    shown.forEachIndexed { index, root ->
      val offset = IntArray(2).also { root.view.getLocationOnScreen(it) }

      fun inputs(node: SemanticsNode): List<Float> =
        node.children.flatMap(::inputs) +
          if (node.layoutInfo.isPlaced && node.config.contains(SemanticsProperties.EditableText)) listOf(node.positionInWindow.y + offset[1]) else emptyList()
      val inputs = inputs(root.semanticsOwner.unmergedRootSemanticsNode)

      fun visit(node: SemanticsNode, home: String, clip: Rect) {
        if (!node.layoutInfo.isPlaced) return // a row the list keeps for reuse: not on screen, still at its old place
        val c = node.config
        val at = node.positionInWindow
        val box = Rect(at.x + offset[0], at.y + offset[1], at.x + offset[0] + node.size.width, at.y + offset[1] + node.size.height)
        var region = home
        var inside = clip
        if (c.getOrNull(SemanticsProperties.TestTag) == "sidebar-drawer") region = "sidebar"
        c.getOrNull(SemanticsProperties.VerticalScrollAxisRange)?.let { range ->
          inside = clip.intersect(box)
          // The chat is the list with the message box below it, whichever end the app counts its rows from.
          // The message box scrolls too, so it is ruled out.
          if (region == "page" && !c.contains(SemanticsProperties.EditableText) && box.height > 0 && inputs.any { it >= box.bottom - 2 }) {
            region = "thread"
            thread = box
            // The list knows no height. A fixed one keeps "how far from the newest message", which is what counts.
            val away = dp(if (range.reverseScrolling) range.value() else range.maxValue() - range.value())
            scroll = "[${TALL - dp(box.height) - away},$TALL,${dp(box.height)},${dp(box.top)}]"
          }
        }
        val words =
          buildString {
            c.getOrNull(SemanticsProperties.EditableText)?.let { append("‹input›").append(it.text) }
              ?: c.getOrNull(SemanticsProperties.Text)?.forEach { append(it.text).append(' ') }
            if (isEmpty()) c.getOrNull(SemanticsProperties.ContentDescription)?.forEach { append("‹").append(it).append("›") }
            if (c.getOrNull(SemanticsProperties.ProgressBarRangeInfo) != null) append("‹spinner›")
          }.trim()
        if (c.getOrNull(SemanticsProperties.Focused) == true) focus = words.take(60).ifEmpty { "something" }
        val visible = inside.intersect(box)
        if (words.isNotEmpty() && visible.width >= 3 * density && visible.height >= 3 * density) {
          now[node.id + index * 10_000_000] = Seen(region, dp(box.left), dp(box.top), dp(box.width), dp(box.height), words)
        }
        node.children.forEach { visit(it, region, inside) }
      }
      val screen = Rect(0f, 0f, root.view.rootView.width.toFloat() + offset[0], root.view.rootView.height.toFloat() + offset[1])
      visit(root.semanticsOwner.unmergedRootSemanticsNode, if (index == 0) "page" else "panel", screen)
    }
    // What is above and below the messages: the header and the message box.
    thread?.let { t ->
      for ((id, s) in now.toList()) {
        if (s.region != "page") continue
        val region = if (s.y + s.h <= dp(t.top) + 2) "header" else if (s.y >= dp(t.bottom) - 2) "composer" else continue
        now[id] = Seen(region, s.x, s.y, s.w, s.h, s.text)
      }
    }

    val changed = JSONArray()
    val gone = JSONArray()
    for ((id, s) in now) {
      val was = last[id]
      if (was != null && was.region == s.region && was.x == s.x && was.y == s.y && was.w == s.w && was.h == s.h && was.text == s.text) continue
      val op = if (was == null || !s.text.startsWith(was.text)) "=" else if (s.text == was.text) "" else "+"
      val text = if (op == "+") s.text.substring(was!!.text.length) else if (op == "=") s.text else ""
      changed.put(JSONArray(listOf(id, s.region, s.x, s.y, s.w, s.h, 1, op, text)))
    }
    for (id in last.keys) if (id !in now) gone.put(JSONArray(listOf(id, 0)))
    last = now
    val scrolls = JSONObject()
    if (scroll.isNotEmpty() && scroll != lastScroll) scrolls.put("thread", JSONArray(scroll))
    lastScroll = scroll
    if (changed.length() > 0 || gone.length() > 0 || scrolls.length() > 0) emit("f", scrolls, changed, gone)
    if (focus != lastFocus) emit("foc", focus.also { lastFocus = it })
    val title = now.values.filter { it.region == "header" }.minByOrNull { it.y * 1000 + it.x }?.text
    if (title != null && title != lastTitle) emit("url", title.also { lastTitle = it })
  }

  override fun query(uri: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = null

  override fun getType(uri: Uri): String? = null

  override fun insert(uri: Uri, values: ContentValues?): Uri? = null

  override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0

  override fun update(uri: Uri, values: ContentValues?, s: String?, a: Array<String>?) = 0

  private companion object {
    const val TALL = 100_000
  }
}
