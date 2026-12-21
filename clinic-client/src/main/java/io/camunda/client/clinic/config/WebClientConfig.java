package io.camunda.client.clinic.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.web.reactive.function.client.WebClient;

@Configuration
public class WebClientConfig {

    @Value("${server.base.url}")
    private String baseUrl;

    @Value("${clinic.internal.token}")
    private String internalToken;

    @Bean
    public WebClient webClient(ClinicStaffRequestSigningFilter staffSigningFilter) {
        return WebClient.builder()
                .baseUrl(baseUrl)
                .defaultHeader(HttpHeaders.CONTENT_TYPE, MediaType.APPLICATION_JSON_VALUE)
                .defaultHeader(HttpHeaders.ACCEPT, MediaType.APPLICATION_JSON_VALUE)
                .defaultHeader("X-Clinic-Internal-Token", internalToken)
                .filter(staffSigningFilter)
                .build();
    }
}