package ai.openclaw.app

import android.app.Activity
import android.app.Application
import android.content.ContentProvider
import android.content.ContentValues
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Process
import android.view.FrameMetrics
import android.view.Window
import java.io.File

/** Test only, never part of a release: one line per drawn frame and the main thread's CPU time, written off the main thread. */
class UxTimer : ContentProvider() {
  private val thread = HandlerThread("ux-timer").apply { start() }
  private val io = Handler(thread.looper)
  private val out by lazy { File(context!!.filesDir, "timer.txt").bufferedWriter() }
  private val cpu = File("/proc/self/task/${Process.myPid()}/schedstat")

  private fun now() = System.currentTimeMillis() * 1_000_000L - System.nanoTime() // wall clock minus the frame clock

  override fun onCreate(): Boolean {
    val listener =
      Window.OnFrameMetricsAvailableListener { _, m, dropped ->
        val start = (m.getMetric(FrameMetrics.INTENDED_VSYNC_TIMESTAMP) + now()) / 1000
        out.appendLine(
          "f $start ${m.getMetric(FrameMetrics.TOTAL_DURATION) / 1000} ${m.getMetric(FrameMetrics.LAYOUT_MEASURE_DURATION) / 1000} " +
            "${m.getMetric(FrameMetrics.ANIMATION_DURATION) / 1000} ${m.getMetric(FrameMetrics.DRAW_DURATION) / 1000} $dropped",
        )
      }
    (context!!.applicationContext as Application).registerActivityLifecycleCallbacks(
      object : Application.ActivityLifecycleCallbacks {
        override fun onActivityCreated(activity: Activity, state: Bundle?) = activity.window.addOnFrameMetricsAvailableListener(listener, io)

        override fun onActivityStarted(activity: Activity) = Unit

        override fun onActivityResumed(activity: Activity) = Unit

        override fun onActivityPaused(activity: Activity) = Unit

        override fun onActivityStopped(activity: Activity) = Unit

        override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit

        override fun onActivityDestroyed(activity: Activity) = Unit
      },
    )
    io.post(
      object : Runnable {
        private var n = 0

        override fun run() {
          out.appendLine("c ${System.currentTimeMillis() * 1000} ${cpu.readText().substringBefore(' ')}")
          if (++n % 10 == 0) out.flush()
          io.postDelayed(this, 20)
        }
      },
    )
    return true
  }

  override fun query(uri: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = null

  override fun getType(uri: Uri): String? = null

  override fun insert(uri: Uri, values: ContentValues?): Uri? = null

  override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0

  override fun update(uri: Uri, values: ContentValues?, s: String?, a: Array<String>?) = 0
}
