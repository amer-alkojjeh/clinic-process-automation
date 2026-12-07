package io.camunda.client.clinic.service;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.ProcessTask;
import io.camunda.client.clinic.dto.Treatment;
import io.camunda.client.clinic.dto.User;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;

import java.util.Map;

@Service
public class UserService {

    private final WebClient webClient;

    public UserService(WebClient webClient) {
        this.webClient = webClient;
    }

    public Mono<ResponseEntity<User>> registerUser(User user) {
        return webClient.post().uri("/client/register").bodyValue(user).retrieve().toEntity(User.class);
    }

    public Mono<Boolean> authenticateUser(User user) {
        return webClient.post().uri("/client/authenticate").bodyValue(user).retrieve()
                .bodyToMono(Boolean.class).defaultIfEmpty(false);
    }

    public Mono<ResponseEntity<ApiResponse<User>>> loginUser(User user) {
        return webClient.post().uri("/client/login").bodyValue(user).retrieve()
                .toEntity(new ParameterizedTypeReference<ApiResponse<User>>() {});
    }

    public Mono<ResponseEntity<ApiResponse<ProcessTask>>> getTaskInfo(String processInstanceId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/task")
                        .queryParam("processInstanceId", processInstanceId).build())
                .retrieve()
                .toEntity(new ParameterizedTypeReference<ApiResponse<ProcessTask>>() {});
    }

    public Mono<ResponseEntity<ApiResponse<Treatment>>> requestTreatment(Treatment treatment) {
        return webClient.post().uri("/client/request-treatment").bodyValue(treatment).retrieve()
                .toEntity(new ParameterizedTypeReference<ApiResponse<Treatment>>() {});
    }

    public Mono<ResponseEntity<Treatment>> getTreatment(Long treatmentId, Long userId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/treatments/{treatmentId}")
                        .queryParam("userId", userId).build(treatmentId))
                .retrieve()
                .toEntity(Treatment.class);
    }

    public Mono<ResponseEntity<Treatment>> respondToTreatment(Long treatmentId, Long userId, boolean accepted) {
        return webClient.post().uri("/client/treatments/{treatmentId}/patient-response", treatmentId)
                .bodyValue(Map.of("userId", userId, "accepted", accepted))
                .retrieve()
                .toEntity(Treatment.class);
    }
}
