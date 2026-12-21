package com.aifoundry.runtime.api;

import com.aifoundry.runtime.provider.StreamCancellation;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

@Component
public class StreamingShutdownCoordinator implements SmartLifecycle {

  private static final long GRACE_PERIOD_SECONDS = 8;
  private static final long CANCELLATION_WAIT_SECONDS = 2;

  private final Object monitor = new Object();
  private final Set<StreamCancellation> activeStreams = new HashSet<>();

  private volatile boolean running;
  private volatile boolean accepting = true;

  public boolean register(StreamCancellation cancellation) {
    synchronized (monitor) {
      if (!accepting) {
        return false;
      }

      activeStreams.add(cancellation);
      return true;
    }
  }

  public void unregister(StreamCancellation cancellation) {
    synchronized (monitor) {
      activeStreams.remove(cancellation);
      monitor.notifyAll();
    }
  }

  @Override
  public void start() {
    synchronized (monitor) {
      accepting = true;
      running = true;
    }
  }

  @Override
  public void stop() {
    Set<StreamCancellation> streamsToCancel;

    synchronized (monitor) {
      if (!running && !accepting) {
        return;
      }

      accepting = false;
      running = false;

      waitForStreams(GRACE_PERIOD_SECONDS);

      streamsToCancel = Set.copyOf(activeStreams);
    }

    for (StreamCancellation cancellation : streamsToCancel) {
      cancellation.cancel();
    }

    synchronized (monitor) {
      waitForStreams(CANCELLATION_WAIT_SECONDS);
    }
  }

  private void waitForStreams(long timeoutSeconds) {
    long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(timeoutSeconds);

    while (!activeStreams.isEmpty()) {
      long remaining = deadline - System.nanoTime();

      if (remaining <= 0) {
        return;
      }

      try {
        TimeUnit.NANOSECONDS.timedWait(monitor, remaining);
      } catch (InterruptedException exception) {
        Thread.currentThread().interrupt();
        return;
      }
    }
  }

  @Override
  public void stop(Runnable callback) {
    try {
      stop();
    } finally {
      callback.run();
    }
  }

  @Override
  public boolean isRunning() {
    return running;
  }

  @Override
  public boolean isAutoStartup() {
    return true;
  }

  @Override
  public int getPhase() {
    return Integer.MAX_VALUE;
  }
}
