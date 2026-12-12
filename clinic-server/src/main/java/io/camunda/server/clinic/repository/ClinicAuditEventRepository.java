package io.camunda.server.clinic.repository;

import io.camunda.server.clinic.dto.ClinicAuditEvent;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ClinicAuditEventRepository extends JpaRepository<ClinicAuditEvent, Long> {
}
