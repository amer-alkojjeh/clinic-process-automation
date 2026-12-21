package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.PatientNotification;
import io.camunda.server.clinic.dto.PatientNotificationView;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.PatientNotificationRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.time.Instant;
import java.util.List;
import java.util.Optional;

@Service
public class PatientNotificationService {
    private final PatientNotificationRepository notifications;
    private final TreatmentRepository treatments;
    private final boolean emailEnabled;

    public PatientNotificationService(
            PatientNotificationRepository notifications,
            TreatmentRepository treatments,
            @Value("${clinic.notifications.email.enabled:false}") boolean emailEnabled) {
        this.notifications = notifications;
        this.treatments = treatments;
        this.emailEnabled = emailEnabled;
    }

    @Transactional
    public PatientNotification recordForTreatment(Long treatmentId, PatientNotification.Kind kind) {
        if (treatmentId == null || kind == null)
            throw new IllegalArgumentException("Notification requires treatment and kind");
        Optional<PatientNotification> existing = notifications.findByTreatmentIdAndKind(treatmentId, kind);
        if (existing.isPresent()) return existing.get();

        Treatment treatment = treatments.findById(treatmentId)
                .orElseThrow(() -> new ResourceNotFoundException("Treatment not found"));
        if (treatment.getUserId() == null)
            throw new IllegalStateException("Cannot notify a treatment without a patient");

        PatientNotification entry = new PatientNotification();
        entry.setTreatmentId(treatmentId);
        entry.setPatientId(treatment.getUserId());
        entry.setKind(kind);
        entry.setCreatedAt(Instant.now());
        entry.setEmailStatus(emailEnabled
                ? PatientNotification.EmailStatus.PENDING
                : PatientNotification.EmailStatus.NOT_REQUESTED);
        if (emailEnabled) entry.setEmailNextAttemptAt(Instant.now());
        return notifications.save(entry);
    }

    @Transactional(readOnly = true)
    public List<PatientNotificationView> getForPatient(Long patientId) {
        if (patientId == null) throw new ResourceNotFoundException("Patient not found");
        return notifications.findTop50ByPatientIdOrderByCreatedAtDesc(patientId)
                .stream().map(PatientNotificationView::from).toList();
    }

    @Transactional
    public void markRead(Long notificationId, Long patientId) {
        if (notificationId == null || patientId == null)
            throw new ResourceNotFoundException("Notification not found");
        PatientNotification entry = notifications.findByIdAndPatientId(notificationId, patientId)
                .orElseThrow(() -> new ResourceNotFoundException("Notification not found"));
        if (entry.getReadAt() == null) entry.setReadAt(Instant.now());
    }
}
