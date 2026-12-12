package io.camunda.server.clinic.repository;

import io.camunda.server.clinic.dto.Feedback;
import org.springframework.data.jpa.repository.JpaRepository;

public interface FeedbackRepository extends JpaRepository<Feedback, Long> {
    boolean existsByTreatmentId(Long treatmentId);
}
