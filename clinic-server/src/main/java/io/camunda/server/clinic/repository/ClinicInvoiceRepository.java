package io.camunda.server.clinic.repository;

import io.camunda.server.clinic.dto.ClinicInvoice;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;

public interface ClinicInvoiceRepository extends JpaRepository<ClinicInvoice, Long> {
    Optional<ClinicInvoice> findByTreatmentId(Long treatmentId);
    Optional<ClinicInvoice> findByTreatmentIdAndPatientId(Long treatmentId, Long patientId);
}
