package com.aifoundry.runtime.provider;

import java.time.Duration;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

public final class StreamTimeoutGuard implements AutoCloseable {

  private final ScheduledExecutorService scheduler;
  private final StreamCancellation cancellation;
  private final Duration idleTimeout;

  private final AtomicLong lastActivityNanos = new AtomicLong(System.nanoTime());

  private ScheduledFuture<?> totalTimeoutTask;
  private ScheduledFuture<?> idleMonitorTask;

  public StreamTimeoutGuard(
      ScheduledExecutorService scheduler,
      StreamCancellation cancellation,
      Duration totalTimeout,
      Duration idleTimeout) {

    this.scheduler = scheduler;
    this.cancellation = cancellation;
    this.idleTimeout = idleTimeout;

    totalTimeoutTask =
        scheduler.schedule(
            () -> cancellation.timeout(new ProviderTimeoutException()),
            totalTimeout.toMillis(),
            TimeUnit.MILLISECONDS);

    long checkIntervalMillis = Math.max(50, Math.min(250, idleTimeout.toMillis() / 4));

    idleMonitorTask =
        scheduler.scheduleAtFixedRate(
            this::checkIdleTimeout,
            checkIntervalMillis,
            checkIntervalMillis,
            TimeUnit.MILLISECONDS);
  }

  public void recordActivity() {
    lastActivityNanos.set(System.nanoTime());
  }

  private void checkIdleTimeout() {
    if (cancellation.shouldStop()) {
      return;
    }

    long elapsedNanos = System.nanoTime() - lastActivityNanos.get();

    if (elapsedNanos >= idleTimeout.toNanos()) {
      cancellation.timeout(new ProviderTimeoutException());
    }
  }

  @Override
  public void close() {
    if (totalTimeoutTask != null) {
      totalTimeoutTask.cancel(false);
    }

    if (idleMonitorTask != null) {
      idleMonitorTask.cancel(false);
    }
  }
}
