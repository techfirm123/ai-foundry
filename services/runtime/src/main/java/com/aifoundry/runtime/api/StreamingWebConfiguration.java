package com.aifoundry.runtime.api;

import java.util.concurrent.ThreadPoolExecutor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

@Configuration
public class StreamingWebConfiguration {

  static final int CORE_POOL_SIZE = 2;
  static final int MAX_POOL_SIZE = 4;
  static final int QUEUE_CAPACITY = 8;
  static final int SHUTDOWN_WAIT_SECONDS = 10;

  @Bean
  public ThreadPoolTaskExecutor streamingExecutor() {
    ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();

    executor.setCorePoolSize(CORE_POOL_SIZE);
    executor.setMaxPoolSize(MAX_POOL_SIZE);
    executor.setQueueCapacity(QUEUE_CAPACITY);
    executor.setThreadNamePrefix("foundry-stream-");

    executor.setRejectedExecutionHandler(new ThreadPoolExecutor.AbortPolicy());

    executor.setWaitForTasksToCompleteOnShutdown(true);
    executor.setAwaitTerminationSeconds(SHUTDOWN_WAIT_SECONDS);

    return executor;
  }
}
