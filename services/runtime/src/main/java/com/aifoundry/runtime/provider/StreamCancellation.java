package com.aifoundry.runtime.provider;

import java.io.InputStream;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicReference;

public final class StreamCancellation {

  private enum State {
    ACTIVE,
    CANCELLED,
    COMPLETED,
    TIMED_OUT
  }

  private final Object stateLock = new Object();

  private volatile State state = State.ACTIVE;
  private volatile RuntimeException timeoutCause;

  private final AtomicReference<CompletableFuture<?>> requestFuture = new AtomicReference<>();

  private final AtomicReference<InputStream> responseBody = new AtomicReference<>();

  public boolean isCancelled() {
    return state == State.CANCELLED;
  }

  public boolean isCompleted() {
    return state == State.COMPLETED;
  }

  public boolean isTimedOut() {
    return state == State.TIMED_OUT;
  }

  public boolean shouldStop() {
    return state != State.ACTIVE;
  }

  public RuntimeException timeoutCause() {
    return timeoutCause;
  }

  public void setRequestFuture(CompletableFuture<?> future) {
    if (future == null) {
      throw new IllegalArgumentException("Request future must not be null.");
    }

    if (!requestFuture.compareAndSet(null, future)) {
      throw new IllegalStateException("A request future has already been registered.");
    }

    if (shouldStop()) {
      cancelRequestFuture();
    }
  }

  public void setResponseBody(InputStream inputStream) {
    if (inputStream == null) {
      throw new IllegalArgumentException("Response body must not be null.");
    }

    if (!responseBody.compareAndSet(null, inputStream)) {
      throw new IllegalStateException("A response body has already been registered.");
    }

    if (shouldStop()) {
      closeResponseBody();
    }
  }

  public void complete() {
    synchronized (stateLock) {
      if (state == State.ACTIVE) {
        state = State.COMPLETED;
      }
    }

    if (isCompleted()) {
      requestFuture.set(null);
    }
  }

  public void cancel() {
    synchronized (stateLock) {
      if (state != State.ACTIVE) {
        return;
      }

      state = State.CANCELLED;
    }

    closeResources();
  }

  public void timeout(RuntimeException cause) {
    if (cause == null) {
      throw new IllegalArgumentException("Timeout cause must not be null.");
    }

    synchronized (stateLock) {
      if (state != State.ACTIVE) {
        return;
      }

      timeoutCause = cause;
      state = State.TIMED_OUT;
    }

    closeResources();
  }

  public void closeResponseBody() {
    InputStream body = responseBody.getAndSet(null);

    if (body != null) {
      try {
        body.close();
      } catch (Exception ignored) {
        // Cleanup must not hide the original failure.
      }
    }
  }

  private void closeResources() {
    cancelRequestFuture();
    closeResponseBody();
  }

  private void cancelRequestFuture() {
    CompletableFuture<?> future = requestFuture.getAndSet(null);

    if (future != null) {
      future.cancel(true);
    }
  }
}
