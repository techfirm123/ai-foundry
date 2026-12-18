package com.aifoundry.runtime;

import java.awt.Desktop;
import java.io.IOException;
import java.net.URI;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

@Component
public class RuntimeBrowserLauncher {

  private static final Logger log = LoggerFactory.getLogger(RuntimeBrowserLauncher.class);

  private final RuntimeAddress runtimeAddress;
  private final boolean openBrowser;

  public RuntimeBrowserLauncher(
      RuntimeAddress runtimeAddress,
      @Value("${foundry.runtime.open-browser:true}") boolean openBrowser) {
    this.runtimeAddress = runtimeAddress;
    this.openBrowser = openBrowser;
  }

  @EventListener(ApplicationReadyEvent.class)
  public void onApplicationReady() {
    String applicationUrl = runtimeAddress.getBaseUrl();

    log.info("AI Foundry runtime is ready.");
    log.info("Application URL: {}", applicationUrl);

    System.out.println("FOUNDRY_READY " + applicationUrl);

    if (!openBrowser) {
      log.info("Automatic browser launch is disabled.");
      return;
    }

    openBrowser(applicationUrl);
  }

  private void openBrowser(String applicationUrl) {
    if (!Desktop.isDesktopSupported()) {
      log.warn("Desktop integration is unavailable. " + "Open {} manually.", applicationUrl);
      return;
    }

    if (!Desktop.getDesktop().isSupported(Desktop.Action.BROWSE)) {
      log.warn("Browser launching is unavailable. Open {} manually.", applicationUrl);
      return;
    }

    try {
      Desktop.getDesktop().browse(URI.create(applicationUrl));
      log.info("Opened AI Foundry in the default browser.");
    } catch (IOException | UnsupportedOperationException exception) {
      log.warn("Could not launch the browser. Open {} manually.", applicationUrl, exception);
    }
  }
}
