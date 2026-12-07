package io.camunda.server.clinic.repository;

import io.camunda.server.clinic.dto.LabOrder;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import java.util.List;
import java.util.Optional;

public interface LabOrderRepository extends JpaRepository<LabOrder, String> {
    Optional<LabOrder> findByTreatmentId(Long treatmentId);
    List<LabOrder> findTop20ByStatusOrderByCreatedAtAsc(LabOrder.Status status);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select o from LabOrder o where o.orderId = :orderId")
    Optional<LabOrder> findLockedByOrderId(@Param("orderId") String orderId);
}
