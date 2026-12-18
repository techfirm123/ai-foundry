# ADR 0004: Local Runtime Browser Security

- Status: Accepted
- Date: 2026-12-18

## Context

AI Foundry serves its React frontend and REST APIs from a local
Spring Boot application.

Binding the server to loopback does not by itself establish that
incoming browser requests are trusted.

The runtime must defend against:

- DNS rebinding
- Cross-origin requests
- Cross-site request forgery
- Untrusted browser origins
- Session theft through JavaScript access to session cookies
- Unintended framing of the application

## Decisions

### Network boundary

- Bind the runtime to 127.0.0.1.
- Validate the HTTP Host header against the expected local host.
- Do not trust arbitrary Host or forwarded-host headers.
- Use an explicit browser Origin allow-list.
- Validate Sec-Fetch-Site when provided.
- Reject cross-site and cross-origin requests.

### Authentication

- Use Spring Security.
- Use an HTTP session-backed SecurityContext.
- Bootstrap a local authenticated browser session through
  POST /api/v1/session.
- Permit bootstrap only from a trusted Origin.
- Do not introduce passwords or external identity providers
  in this milestone.

The local principal is a runtime session identity, not a
verified human identity.

### Session management

- Use the FOUNDRY_SESSION cookie.
- HttpOnly enabled.
- SameSite Strict.
- Cookie-only session tracking.
- Thirty-minute idle timeout.
- Explicit session invalidation on logout.

### CSRF

- Use HttpSessionCsrfTokenRepository.
- Return the CSRF token through the session API.
- Keep the token in frontend memory.
- Require X-CSRF-TOKEN on state-changing requests.
- Exempt only the session bootstrap request, which is protected
  by strict Origin validation.

### Browser security headers

- Content-Security-Policy
- X-Content-Type-Options
- X-Frame-Options
- Referrer-Policy
- Permissions-Policy

### Development and production

Production trusts only the application origin.

Development additionally trusts the Vite origin through the
Spring development profile and Vite's backend proxy.

## Consequences

- The frontend must establish a session before using protected APIs.
- State-changing API requests require a CSRF token.
- Direct access through localhost or arbitrary hostnames is not supported.
- The initial runtime uses HTTP on loopback; the session cookie
  therefore does not use the Secure attribute.
- Local operating-system processes are outside this browser-origin
  security boundary.
- XSS prevention remains essential.
- Dynamic port handling will be addressed in FND-005C.

## Security principle

Localhost is a network boundary, not an authentication mechanism.
