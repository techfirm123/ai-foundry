package com.aifoundry.runtime.provider;

import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class StreamTimeoutConfiguration {

  @Bean(name = "streamingTimeoutScheduler", destroyMethod = "shutdownNow")
  public ScheduledExecutorService streamingTimeoutScheduler() {
    ScheduledThreadPoolExecutor scheduler =
        new ScheduledThreadPoolExecutor(
            2,
            runnable -> {
              Thread thread = new Thread(runnable, "foundry-stream-timeout");
              thread.setDaemon(true);
              return thread;
            });

    scheduler.setRemoveOnCancelPolicy(true);
    scheduler.setExecuteExistingDelayedTasksAfterShutdownPolicy(false);
    scheduler.setContinueExistingPeriodicTasksAfterShutdownPolicy(false);

    return scheduler;
  }
}
