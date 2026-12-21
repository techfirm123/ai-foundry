package com.aifoundry.runtime.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

class StreamingWebConfigurationTest {

  @Test
  void shouldRejectRequestsWhenWorkersAndQueueAreFull() throws Exception {
    ThreadPoolTaskExecutor executor = new StreamingWebConfiguration().streamingExecutor();

    CountDownLatch activeWorkers = new CountDownLatch(4);
    CountDownLatch releaseWorkers = new CountDownLatch(1);

    executor.initialize();

    try {
      Runnable blockingTask =
          () -> {
            activeWorkers.countDown();

            try {
              releaseWorkers.await();
            } catch (InterruptedException exception) {
              Thread.currentThread().interrupt();
            }
          };

      // Fill the two core workers and the eight queue positions.
      for (int index = 0; index < 10; index++) {
        executor.execute(blockingTask);
      }

      // The next two submissions expand the pool to its maximum of four.
      executor.execute(blockingTask);
      executor.execute(blockingTask);

      assertThat(activeWorkers.await(5, TimeUnit.SECONDS)).isTrue();

      assertThat(executor.getPoolSize()).isEqualTo(4);
      assertThat(executor.getActiveCount()).isEqualTo(4);
      assertThat(executor.getThreadPoolExecutor().getQueue()).hasSize(8);

      // All worker slots and queue positions are occupied.
      assertThatThrownBy(() -> executor.execute(() -> {}))
          .isInstanceOf(TaskRejectedException.class);

    } finally {
      releaseWorkers.countDown();
      executor.shutdown();
    }
  }

  @Test
  void shouldUseExpectedCapacityLimits() {
    assertThat(StreamingWebConfiguration.CORE_POOL_SIZE).isEqualTo(2);
    assertThat(StreamingWebConfiguration.MAX_POOL_SIZE).isEqualTo(4);
    assertThat(StreamingWebConfiguration.QUEUE_CAPACITY).isEqualTo(8);
  }
}
