package com.aifoundry.runtime.security;

import com.aifoundry.runtime.RuntimeAddress;
import java.util.Arrays;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.csrf.CsrfTokenRequestAttributeHandler;
import org.springframework.security.web.csrf.HttpSessionCsrfTokenRepository;
import org.springframework.security.web.util.matcher.RequestMatcher;

@Configuration
@EnableWebSecurity
public class SecurityConfiguration {

  @Bean
  public SecurityContextRepository securityContextRepository() {
    return new HttpSessionSecurityContextRepository();
  }

  @Bean
  public HttpSessionCsrfTokenRepository csrfTokenRepository() {
    HttpSessionCsrfTokenRepository repository = new HttpSessionCsrfTokenRepository();

    repository.setHeaderName("X-CSRF-TOKEN");

    return repository;
  }

  @Bean
  public SecurityFilterChain securityFilterChain(
      HttpSecurity http,
      SecurityContextRepository securityContextRepository,
      HttpSessionCsrfTokenRepository csrfTokenRepository,
      RuntimeAddress runtimeAddress,
      @Value("${foundry.security.allowed-origins}") String allowedOrigins)
      throws Exception {

    Set<String> trustedOrigins =
        Arrays.stream(allowedOrigins.split(","))
            .map(String::trim)
            .filter(value -> !value.isBlank())
            .collect(Collectors.toUnmodifiableSet());

    LocalOriginFilter originFilter = new LocalOriginFilter(runtimeAddress, trustedOrigins);

    RequestMatcher sessionBootstrapMatcher =
        request -> {
          String requestUri = request.getRequestURI();
          String contextPath = request.getContextPath();

          String applicationPath = requestUri;

          if (contextPath != null
              && !contextPath.isEmpty()
              && applicationPath.startsWith(contextPath)) {

            applicationPath = applicationPath.substring(contextPath.length());
          }

          return HttpMethod.POST.matches(request.getMethod())
              && "/api/v1/session".equals(applicationPath);
        };

    http.securityContext(context -> context.securityContextRepository(securityContextRepository))
        .sessionManagement(
            session -> session.sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED))
        .csrf(csrf ->
            csrf.csrfTokenRepository(csrfTokenRepository)
                .csrfTokenRequestHandler(new CsrfTokenRequestAttributeHandler())
                .ignoringRequestMatchers(sessionBootstrapMatcher))
        .authorizeHttpRequests(authorize ->
            authorize
                .requestMatchers("/", "/index.html", "/assets/**", "/favicon.ico")
                .permitAll()
                .requestMatchers(HttpMethod.GET, "/api/v1/health")
                .permitAll()
                .requestMatchers(HttpMethod.POST, "/api/v1/session")
                .permitAll()
                .requestMatchers("/api/v1/session")
                .authenticated()
                .requestMatchers("/api/**")
                .authenticated()
                .anyRequest()
                .permitAll())
        .exceptionHandling(exceptions ->
            exceptions.authenticationEntryPoint(
                (request, response, exception) -> response.sendError(401)))
        .formLogin(AbstractHttpConfigurer::disable)
        .httpBasic(AbstractHttpConfigurer::disable)
        .logout(AbstractHttpConfigurer::disable)
        .cors(AbstractHttpConfigurer::disable)
        .requestCache(AbstractHttpConfigurer::disable)
        .addFilterBefore(originFilter, CsrfFilter.class);

    return http.build();
  }
}
