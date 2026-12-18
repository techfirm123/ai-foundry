package com.aifoundry.runtime.api;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AnonymousAuthenticationToken;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.security.web.csrf.HttpSessionCsrfTokenRepository;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/session")
public class SessionController {

  private final SecurityContextRepository securityContextRepository;
  private final HttpSessionCsrfTokenRepository csrfTokenRepository;
  private final long sessionTimeoutSeconds;

  public SessionController(
      SecurityContextRepository securityContextRepository,
      HttpSessionCsrfTokenRepository csrfTokenRepository,
      @Value("${foundry.security.session-timeout-seconds:1800}") long sessionTimeoutSeconds) {
    this.securityContextRepository = securityContextRepository;
    this.csrfTokenRepository = csrfTokenRepository;
    this.sessionTimeoutSeconds = sessionTimeoutSeconds;
  }

  @GetMapping
  public ResponseEntity<SessionResponse> getSession(
      HttpServletRequest request, HttpServletResponse response) {
    return ResponseEntity.ok(createSessionResponse(request, response));
  }

  @PostMapping
  public ResponseEntity<SessionResponse> createSession(
      HttpServletRequest request, HttpServletResponse response) {
    Authentication currentAuthentication = SecurityContextHolder.getContext().getAuthentication();

    boolean alreadyAuthenticated =
        currentAuthentication != null
            && currentAuthentication.isAuthenticated()
            && !(currentAuthentication instanceof AnonymousAuthenticationToken);

    if (!alreadyAuthenticated) {
      // Rotate an existing anonymous session ID, if one exists.
      if (request.getSession(false) != null) {
        request.changeSessionId();
      }

      // Do not carry an anonymous-session CSRF token into the
      // authenticated session.
      csrfTokenRepository.saveToken(null, request, response);

      Authentication authentication =
          new UsernamePasswordAuthenticationToken(
              "local-user", null, List.of(new SimpleGrantedAuthority("ROLE_LOCAL_USER")));

      SecurityContext context = SecurityContextHolder.createEmptyContext();

      context.setAuthentication(authentication);

      SecurityContextHolder.setContext(context);

      securityContextRepository.saveContext(context, request, response);
    }

    return ResponseEntity.ok(createSessionResponse(request, response));
  }

  @DeleteMapping
  public ResponseEntity<Void> endSession(HttpServletRequest request, HttpServletResponse response) {
    response.setHeader("Cache-Control", "no-store");

    SecurityContextHolder.clearContext();

    HttpSession session = request.getSession(false);

    if (session != null) {
      session.invalidate();
    }

    return ResponseEntity.noContent().build();
  }

  private SessionResponse createSessionResponse(
      HttpServletRequest request, HttpServletResponse response) {
    CsrfToken csrfToken = csrfTokenRepository.loadToken(request);

    if (csrfToken == null) {
      csrfToken = csrfTokenRepository.generateToken(request);

      csrfTokenRepository.saveToken(csrfToken, request, response);
    }

    response.setHeader("Cache-Control", "no-store");
    response.setHeader("Pragma", "no-cache");

    return new SessionResponse(true, csrfToken.getToken(), sessionTimeoutSeconds);
  }

  public record SessionResponse(boolean authenticated, String csrfToken, long expiresInSeconds) {}
}
