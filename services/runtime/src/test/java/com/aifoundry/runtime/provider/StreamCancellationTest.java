package com.aifoundry.runtime.provider;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

class StreamCancellationTest {

  @Test
  void shouldCancelRequestAndCloseResponseBodyExactlyOnce() {
    StreamCancellation cancellation = new StreamCancellation();
    CompletableFuture<Void> requestFuture = new CompletableFuture<>();
    TrackingInputStream responseBody = new TrackingInputStream();

    cancellation.setRequestFuture(requestFuture);
    cancellation.setResponseBody(responseBody);

    cancellation.cancel();
    cancellation.cancel();

    assertThat(cancellation.isCancelled()).isTrue();
    assertThat(cancellation.isCompleted()).isFalse();
    assertThat(requestFuture.isCancelled()).isTrue();
    assertThat(responseBody.closeCount()).isEqualTo(1);
  }

  @Test
  void shouldCloseResponseBodyRegisteredAfterCancellation() {
    StreamCancellation cancellation = new StreamCancellation();

    cancellation.cancel();

    TrackingInputStream responseBody = new TrackingInputStream();
    cancellation.setResponseBody(responseBody);

    assertThat(cancellation.isCancelled()).isTrue();
    assertThat(responseBody.closeCount()).isEqualTo(1);
  }

  @Test
  void shouldCancelRequestFutureRegisteredAfterCancellation() {
    StreamCancellation cancellation = new StreamCancellation();

    cancellation.cancel();

    CompletableFuture<Void> requestFuture = new CompletableFuture<>();
    cancellation.setRequestFuture(requestFuture);

    assertThat(requestFuture.isCancelled()).isTrue();
  }

  @Test
  void shouldNotCancelCompletedRequest() {
    StreamCancellation cancellation = new StreamCancellation();
    CompletableFuture<Void> requestFuture = new CompletableFuture<>();
    TrackingInputStream responseBody = new TrackingInputStream();

    cancellation.setRequestFuture(requestFuture);
    cancellation.setResponseBody(responseBody);

    cancellation.closeResponseBody();
    cancellation.complete();
    cancellation.cancel();

    assertThat(cancellation.isCompleted()).isTrue();
    assertThat(cancellation.isCancelled()).isFalse();
    assertThat(requestFuture.isCancelled()).isFalse();
    assertThat(responseBody.closeCount()).isEqualTo(1);
  }

  @Test
  void shouldCloseResponseBodyExactlyOnceWhenRegistrationRacesWithCancellation() throws Exception {

    for (int iteration = 0; iteration < 100; iteration++) {
      StreamCancellation cancellation = new StreamCancellation();
      TrackingInputStream responseBody = new TrackingInputStream();
      CountDownLatch start = new CountDownLatch(1);

      ExecutorService executor = Executors.newFixedThreadPool(2);

      try {
        var registration =
            executor.submit(() -> {
              await(start);
              cancellation.setResponseBody(responseBody);
            });

        var cancellationTask =
            executor.submit(() -> {
              await(start);
              cancellation.cancel();
            });

        start.countDown();

        registration.get(5, TimeUnit.SECONDS);
        cancellationTask.get(5, TimeUnit.SECONDS);

        assertThat(cancellation.isCancelled()).isTrue();
        assertThat(responseBody.closeCount()).isEqualTo(1);

      } finally {
        executor.shutdownNow();
      }
    }
  }

  private void await(CountDownLatch latch) {
    try {
      if (!latch.await(5, TimeUnit.SECONDS)) {
        throw new IllegalStateException("Test synchronization timed out.");
      }
    } catch (InterruptedException exception) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException("Test synchronization was interrupted.", exception);
    }
  }

  private static final class TrackingInputStream extends ByteArrayInputStream {

    private final AtomicInteger closeCount = new AtomicInteger();

    private TrackingInputStream() {
      super(new byte[] {1, 2, 3});
    }

    @Override
    public void close() throws IOException {
      closeCount.incrementAndGet();
      super.close();
    }

    private int closeCount() {
      return closeCount.get();
    }
  }
}
