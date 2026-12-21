package com.aifoundry.runtime.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.aifoundry.runtime.provider.StreamCancellation;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class StreamingShutdownCoordinatorTest {

  @Test
  void shouldRejectNewStreamsAfterShutdownStarts() {
    StreamingShutdownCoordinator coordinator = new StreamingShutdownCoordinator();
    coordinator.start();

    assertThat(coordinator.register(new StreamCancellation())).isTrue();

    Thread shutdown = new Thread(coordinator::stop);

    shutdown.start();

    try {
      // Wait until shutdown closes admission.
      long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);

      while (coordinator.isRunning() && System.nanoTime() < deadline) {
        Thread.yield();
      }

      assertThat(coordinator.isRunning()).isFalse();
      assertThat(coordinator.register(new StreamCancellation())).isFalse();

    } finally {
      shutdown.interrupt();

      try {
        shutdown.join(2_000);
      } catch (InterruptedException exception) {
        Thread.currentThread().interrupt();
      }
    }
  }

  @Test
  void shouldCancelStreamsThatExceedGracePeriod() throws Exception {
    StreamingShutdownCoordinator coordinator = new StreamingShutdownCoordinator();
    coordinator.start();

    StreamCancellation cancellation = new StreamCancellation();
    assertThat(coordinator.register(cancellation)).isTrue();

    CountDownLatch shutdownFinished = new CountDownLatch(1);

    Thread shutdown =
        new Thread(() -> {
          try {
            coordinator.stop();
          } finally {
            shutdownFinished.countDown();
          }
        });

    shutdown.start();

    assertThat(shutdownFinished.await(12, TimeUnit.SECONDS)).isTrue();
    assertThat(cancellation.isCancelled()).isTrue();
    assertThat(coordinator.register(new StreamCancellation())).isFalse();
  }

  @Test
  void shouldFinishImmediatelyWhenNoStreamsAreActive() {
    StreamingShutdownCoordinator coordinator = new StreamingShutdownCoordinator();
    coordinator.start();

    coordinator.stop();

    assertThat(coordinator.isRunning()).isFalse();
    assertThat(coordinator.register(new StreamCancellation())).isFalse();
  }
}
