package com.aifoundry.runtime.security;

import com.aifoundry.runtime.RuntimeAddress;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.Locale;
import java.util.Set;
import org.springframework.web.filter.OncePerRequestFilter;

public final class LocalOriginFilter extends OncePerRequestFilter {

  private static final Set<String> SAFE_METHODS = Set.of("GET", "HEAD", "OPTIONS");

  private static final String CONTENT_SECURITY_POLICY =
      "default-src 'self'; "
          + "script-src 'self'; "
          + "style-src 'self'; "
          + "img-src 'self' data:; "
          + "font-src 'self'; "
          + "connect-src 'self'; "
          + "object-src 'none'; "
          + "base-uri 'self'; "
          + "frame-ancestors 'none'; "
          + "form-action 'self'";

  private final RuntimeAddress runtimeAddress;
  private final Set<String> allowedOrigins;

  public LocalOriginFilter(RuntimeAddress runtimeAddress, Set<String> allowedOrigins) {
    this.runtimeAddress = runtimeAddress;
    this.allowedOrigins = Set.copyOf(allowedOrigins);
  }

  @Override
  protected void doFilterInternal(
      HttpServletRequest request, HttpServletResponse response, FilterChain filterChain)
      throws ServletException, IOException {

    applySecurityHeaders(response);

    if (!isAllowedHost(request)) {
      reject(response);
      return;
    }

    if (!isAllowedFetchSite(request)) {
      reject(response);
      return;
    }

    if (!isAllowedOrigin(request)) {
      reject(response);
      return;
    }

    if (!hasRequiredOriginForMutation(request)) {
      reject(response);
      return;
    }

    filterChain.doFilter(request, response);
  }

  private boolean isAllowedHost(HttpServletRequest request) {
    String host = request.getHeader("Host");

    return host != null && runtimeAddress.getHost().equalsIgnoreCase(host.trim());
  }

  private boolean isAllowedFetchSite(HttpServletRequest request) {
    String fetchSite = request.getHeader("Sec-Fetch-Site");

    if (fetchSite == null || fetchSite.isBlank()) {
      return true;
    }

    String normalized = fetchSite.toLowerCase(Locale.ROOT);

    return "same-origin".equals(normalized) || "none".equals(normalized);
  }

  private boolean isAllowedOrigin(HttpServletRequest request) {
    String origin = request.getHeader("Origin");

    if (origin == null) {
      return true;
    }

    return allowedOrigins.contains(origin) || runtimeAddress.getBaseUrl().equals(origin);
  }

  private boolean hasRequiredOriginForMutation(HttpServletRequest request) {
    String method = request.getMethod().toUpperCase(Locale.ROOT);

    if (SAFE_METHODS.contains(method)) {
      return true;
    }

    String origin = request.getHeader("Origin");

    return origin != null
        && (allowedOrigins.contains(origin) || runtimeAddress.getBaseUrl().equals(origin));
  }

  private void applySecurityHeaders(HttpServletResponse response) {
    response.setHeader("Content-Security-Policy", CONTENT_SECURITY_POLICY);
    response.setHeader("X-Content-Type-Options", "nosniff");
    response.setHeader("X-Frame-Options", "DENY");
    response.setHeader("Referrer-Policy", "strict-origin-when-cross-origin");
    response.setHeader("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
  }

  private void reject(HttpServletResponse response) throws IOException {
    response.sendError(HttpServletResponse.SC_FORBIDDEN);
  }
}
