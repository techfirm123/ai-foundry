package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecutionEventRepository;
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
}
