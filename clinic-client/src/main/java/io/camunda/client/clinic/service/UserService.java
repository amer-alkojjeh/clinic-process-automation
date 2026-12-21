package io.camunda.client.clinic.service;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.ClinicTreatmentView;
import io.camunda.client.clinic.dto.ClinicInvoiceView;
import io.camunda.client.clinic.dto.PatientNotificationView;
import io.camunda.client.clinic.dto.ClinicStaffAccountView;
import io.camunda.client.clinic.dto.ClinicStaffCreateRequest;
import io.camunda.client.clinic.dto.ProcessTask;
import io.camunda.client.clinic.dto.Treatment;
import io.camunda.client.clinic.dto.User;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;

import java.util.List;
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

    public Mono<ResponseEntity<ClinicStaffAccountView>> authenticateClinicStaff(String username, String password) {
        return webClient.post()
                .uri("/client/clinic/staff/authenticate")
                .bodyValue(Map.of("username", username, "password", password))
                .retrieve()
                .toEntity(ClinicStaffAccountView.class);
    }

    public Mono<ResponseEntity<List<ClinicStaffAccountView>>> getClinicStaffAccounts(Long actorId) {
        return webClient.get()
                .uri("/client/clinic/staff")
                .header("X-Clinic-Staff-Id", actorId.toString())
                .retrieve()
                .toEntity(new ParameterizedTypeReference<List<ClinicStaffAccountView>>() {});
    }

    public Mono<ResponseEntity<ClinicStaffAccountView>> createClinicStaffAccount(ClinicStaffCreateRequest request, Long actorId) {
        return webClient.post()
                .uri("/client/clinic/staff")
                .header("X-Clinic-Staff-Id", actorId.toString())
                .bodyValue(request)
                .retrieve()
                .toEntity(ClinicStaffAccountView.class);
    }

    public Mono<ResponseEntity<ClinicStaffAccountView>> setClinicStaffEnabled(Long id, boolean enabled, Long actorId) {
        return webClient.patch()
                .uri("/client/clinic/staff/{id}/enabled", id)
                .header("X-Clinic-Staff-Id", actorId.toString())
                .bodyValue(Map.of("enabled", enabled))
                .retrieve()
                .toEntity(ClinicStaffAccountView.class);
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

    public Mono<ResponseEntity<List<ClinicTreatmentView>>> getClinicQueue(Long actorId) {
        return webClient.get().uri("/client/clinic/treatments")
                .header("X-Clinic-Staff-Id", actorId.toString())
                .retrieve()
                .toEntity(new ParameterizedTypeReference<List<ClinicTreatmentView>>() {});
    }

    public Mono<ResponseEntity<ClinicTreatmentView>> getClinicTreatment(Long treatmentId, Long actorId) {
        return webClient.get().uri("/client/clinic/treatments/{treatmentId}", treatmentId)
                .header("X-Clinic-Staff-Id", actorId.toString())
                .retrieve()
                .toEntity(ClinicTreatmentView.class);
    }

    public Mono<ResponseEntity<Treatment>> reviewClinicRequest(Long treatmentId, boolean approved, Long actorId) {
        return webClient.post().uri("/client/treatments/{treatmentId}/clinic-review", treatmentId)
                .header("X-Clinic-Staff-Id", actorId.toString())
                .bodyValue(Map.of("approved", approved))
                .retrieve()
                .toEntity(Treatment.class);
    }

    public Mono<ResponseEntity<Treatment>> completeClinicDecision(
            Long treatmentId, String proposedDate, String proposedTime, String comments, Long actorId) {
        return webClient.post().uri("/client/treatments/{treatmentId}/clinic-decision", treatmentId)
                .header("X-Clinic-Staff-Id", actorId.toString())
                .bodyValue(Map.of(
                        "proposedDate", proposedDate == null ? "" : proposedDate,
                        "proposedTime", proposedTime == null ? "" : proposedTime,
                        "comments", comments == null ? "" : comments
                ))
                .retrieve()
                .toEntity(Treatment.class);
    }

    public Mono<ResponseEntity<Boolean>> isFeedbackAvailable(Long treatmentId, Long userId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/treatments/{treatmentId}/feedback-availability")
                        .queryParam("userId", userId).build(treatmentId))
                .retrieve()
                .toEntity(Boolean.class);
    }

    public Mono<ResponseEntity<Void>> submitFeedback(Long treatmentId, Long userId, String rating, String comments) {
        return webClient.post()
                .uri("/client/treatments/{treatmentId}/feedback", treatmentId)
                .bodyValue(Map.of(
                        "userId", userId,
                        "rating", rating,
                        "comments", comments == null ? "" : comments
                ))
                .retrieve()
                .toBodilessEntity();
    }

    public Mono<ResponseEntity<List<PatientNotificationView>>> getPatientNotifications(Long userId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/notifications")
                        .queryParam("userId", userId).build())
                .retrieve().toEntity(new ParameterizedTypeReference<List<PatientNotificationView>>() {});
    }

    public Mono<ResponseEntity<Void>> markPatientNotificationRead(Long notificationId, Long userId) {
        return webClient.post()
                .uri(uriBuilder -> uriBuilder.path("/client/notifications/{id}/read")
                        .queryParam("userId", userId).build(notificationId))
                .retrieve().toBodilessEntity();
    }

    public Mono<ResponseEntity<List<Treatment>>> getTreatmentsForUser(Long userId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/treatments")
                        .queryParam("userId", userId).build())
                .retrieve()
                .toEntity(new ParameterizedTypeReference<List<Treatment>>() {});
    }

    public Mono<ResponseEntity<ClinicInvoiceView>> getCheckoutDraft(Long treatmentId, Long userId) {
        return webClient.get()
                .uri(uriBuilder -> uriBuilder.path("/client/treatments/{treatmentId}/invoice")
                        .queryParam("userId", userId).build(treatmentId))
                .retrieve().toEntity(ClinicInvoiceView.class);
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
