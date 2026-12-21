package com.aifoundry.runtime.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.aifoundry.runtime.provider.StreamCancellation;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class StreamingShutdownCoordinatorTest {

  @Test
  void shouldRejectNewStreamsAndAllowActiveStreamToFinishDuringGracePeriod()
      throws InterruptedException {

    StreamingShutdownCoordinator coordinator = new StreamingShutdownCoordinator();
    coordinator.start();

    StreamCancellation activeStream = new StreamCancellation();
    assertThat(coordinator.register(activeStream)).isTrue();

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

    try {
      awaitShutdownAdmissionClosed(coordinator);

      assertThat(coordinator.register(new StreamCancellation())).isFalse();

      coordinator.unregister(activeStream);

      assertThat(shutdownFinished.await(2, TimeUnit.SECONDS)).isTrue();
      assertThat(activeStream.isCancelled()).isFalse();

    } finally {
      coordinator.unregister(activeStream);
      shutdown.join(2_000);
    }
  }

  @Test
  void shouldCancelStreamsThatExceedGracePeriod() throws InterruptedException {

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

    long startedAt = System.nanoTime();

    coordinator.stop();

    long elapsedMillis = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startedAt);

    assertThat(coordinator.isRunning()).isFalse();
    assertThat(coordinator.register(new StreamCancellation())).isFalse();
    assertThat(elapsedMillis).isLessThan(1_000);
  }

  private void awaitShutdownAdmissionClosed(StreamingShutdownCoordinator coordinator)
      throws InterruptedException {

    long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);

    while (coordinator.isRunning() && System.nanoTime() < deadline) {
      Thread.sleep(5);
    }

    assertThat(coordinator.isRunning()).isFalse();
  }
}
