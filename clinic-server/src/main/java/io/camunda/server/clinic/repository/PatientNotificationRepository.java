package io.camunda.server.clinic.repository;

import io.camunda.server.clinic.dto.PatientNotification;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.List;
import java.util.Optional;

public interface PatientNotificationRepository extends JpaRepository<PatientNotification, Long> {
    Optional<PatientNotification> findByTreatmentIdAndKind(
            Long treatmentId, PatientNotification.Kind kind);
    List<PatientNotification> findTop50ByPatientIdOrderByCreatedAtDesc(Long patientId);
    Optional<PatientNotification> findByIdAndPatientId(Long id, Long patientId);
    List<PatientNotification> findTop20ByEmailStatusAndEmailNextAttemptAtLessThanEqualOrderByCreatedAtAsc(
            PatientNotification.EmailStatus status, Instant now);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select n from PatientNotification n where n.id = :id")
    Optional<PatientNotification> findLockedById(@org.springframework.data.repository.query.Param("id") Long id);
}
