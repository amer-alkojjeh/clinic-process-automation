package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.PatientNotification;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.PatientNotificationRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class PatientNotificationServiceTest {
    private PatientNotificationRepository notifications;
    private TreatmentRepository treatments;
    private PatientNotificationService service;

    @BeforeEach
    void setup() {
        notifications = mock(PatientNotificationRepository.class);
        treatments = mock(TreatmentRepository.class);
        service = new PatientNotificationService(notifications, treatments, false);
    }

    @Test
    void createsMinimalPortalNoticeWithEmailDisabled() {
        Treatment treatment = new Treatment();
        treatment.setId(42L);
        treatment.setUserId(7L);
        when(treatments.findById(42L)).thenReturn(Optional.of(treatment));
        when(notifications.save(any(PatientNotification.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));
        PatientNotification notice = service.recordForTreatment(
                42L, PatientNotification.Kind.CLINIC_DECISION_AVAILABLE);
        assertEquals(7L, notice.getPatientId());
        assertEquals(42L, notice.getTreatmentId());
        assertNotNull(notice.getCreatedAt());
        assertEquals(PatientNotification.EmailStatus.NOT_REQUESTED, notice.getEmailStatus());
        assertNull(notice.getEmailNextAttemptAt());
        verify(notifications).save(any(PatientNotification.class));
    }

    @Test
    void repeatedWorkflowExecutionKeepsOneNotice() {
        PatientNotification existing = new PatientNotification();
        when(notifications.findByTreatmentIdAndKind(42L, PatientNotification.Kind.FEEDBACK_AVAILABLE))
                .thenReturn(Optional.of(existing));
        assertSame(existing, service.recordForTreatment(
                42L, PatientNotification.Kind.FEEDBACK_AVAILABLE));
        verifyNoInteractions(treatments);
        verify(notifications, never()).save(any(PatientNotification.class));
    }

    @Test
    void onlyOwnerMayMarkNotificationRead() {
        PatientNotification existing = new PatientNotification();
        existing.setPatientId(7L);
        when(notifications.findByIdAndPatientId(11L, 7L)).thenReturn(Optional.of(existing));
        service.markRead(11L, 7L);
        assertNotNull(existing.getReadAt());
        assertThrows(ResourceNotFoundException.class, () -> service.markRead(11L, 8L));
        var readOnce=existing.getReadAt();
        service.markRead(11L, 7L);
        assertEquals(readOnce, existing.getReadAt());
    }

    @Test
    void inboxIsFilteredByPatientIdentifier() {
        PatientNotification existing = new PatientNotification();
        existing.setTreatmentId(42L);
        existing.setKind(PatientNotification.Kind.FEEDBACK_AVAILABLE);
        when(notifications.findTop50ByPatientIdOrderByCreatedAtDesc(7L))
                .thenReturn(List.of(existing));
        var result=service.getForPatient(7L);
        assertEquals(1, result.size());
        assertEquals("FEEDBACK_AVAILABLE", result.get(0).kind());
        verify(notifications).findTop50ByPatientIdOrderByCreatedAtDesc(7L);
    }
}
