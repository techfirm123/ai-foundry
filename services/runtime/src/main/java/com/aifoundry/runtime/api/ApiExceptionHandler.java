package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecutionEventRepository;
import com.aifoundry.runtime.provider.ModelNotFoundException;
import com.aifoundry.runtime.provider.ProviderInferenceException;
import com.aifoundry.runtime.provider.ProviderTimeoutException;
import com.aifoundry.runtime.provider.ProviderUnavailableException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class ApiExceptionHandler {

  @ExceptionHandler(IllegalArgumentException.class)
  public ResponseEntity<ApiErrorResponse> handleBadRequest(IllegalArgumentException exception) {
    return ResponseEntity.badRequest()
        .body(new ApiErrorResponse("BAD_REQUEST", exception.getMessage()));
  }

  @ExceptionHandler(AgentExecutionEventRepository.ExecutionNotFoundException.class)
  public ResponseEntity<ApiErrorResponse> handleExecutionNotFound(
      AgentExecutionEventRepository.ExecutionNotFoundException exception) {
    return ResponseEntity.status(HttpStatus.NOT_FOUND)
        .body(new ApiErrorResponse("EXECUTION_NOT_FOUND", exception.getMessage()));
  }

  @ExceptionHandler(ModelNotFoundException.class)
  public ResponseEntity<ApiErrorResponse> handleModelNotFound(ModelNotFoundException exception) {
    return ResponseEntity.status(HttpStatus.NOT_FOUND)
        .body(new ApiErrorResponse("MODEL_NOT_FOUND", exception.getMessage()));
  }

  @ExceptionHandler(ProviderTimeoutException.class)
  public ResponseEntity<ApiErrorResponse> handleProviderTimeout(
      ProviderTimeoutException exception) {
    return ResponseEntity.status(HttpStatus.GATEWAY_TIMEOUT)
        .body(new ApiErrorResponse("PROVIDER_TIMEOUT", exception.getMessage()));
  }

  @ExceptionHandler(ProviderUnavailableException.class)
  public ResponseEntity<ApiErrorResponse> handleProviderUnavailable(
      ProviderUnavailableException exception) {
    return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
        .body(new ApiErrorResponse("PROVIDER_UNAVAILABLE", exception.getMessage()));
  }

  @ExceptionHandler(ProviderInferenceException.class)
  public ResponseEntity<ApiErrorResponse> handleProviderInference(
      ProviderInferenceException exception) {
    return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
        .body(new ApiErrorResponse("PROVIDER_INFERENCE_FAILED", exception.getMessage()));
  }
}
