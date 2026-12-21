package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.dto.LabOrderEvent;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.LabOrderRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.camunda.bpm.engine.RuntimeService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

@Service
public class LabOrderService {
    private final LabOrderRepository orders;
    private final TreatmentRepository treatments;
    private final RuntimeService runtimeService;

    public LabOrderService(LabOrderRepository orders, TreatmentRepository treatments,
                           RuntimeService runtimeService) {
        this.orders = orders;
        this.treatments = treatments;
        this.runtimeService = runtimeService;
    }

    @Transactional
    public LabOrder requestForTreatment(Long treatmentId) {
        if (treatmentId == null)
            throw new IllegalArgumentException("Lab order requires a treatment identifier");
        Optional<LabOrder> previous = orders.findByTreatmentId(treatmentId);
        if (previous.isPresent()) return previous.get();

        Treatment treatment = treatments.findById(treatmentId)
                .orElseThrow(() -> new ResourceNotFoundException("Treatment not found"));
        if (treatment.getStatus() != Treatment.AppointmentStatus.CONFIRMED
                && treatment.getStatus() != Treatment.AppointmentStatus.COMPLETED)
            throw new WorkflowConflictException("Lab order requires a confirmed treatment");
        if (treatment.getType() == null || treatment.getType().isBlank())
            throw new WorkflowConflictException("Lab order requires a treatment description");
        if ("Routine Check Up / Consultancy".equalsIgnoreCase(treatment.getType().trim()))
            throw new WorkflowConflictException("Routine checkups do not require a lab order in this BPMN model");

        LabOrder order = new LabOrder();
        order.setOrderId(UUID.randomUUID().toString());
        order.setTreatmentId(treatmentId);
        order.setTreatmentType(treatment.getType().trim());
        order.setStatus(LabOrder.Status.QUEUED);
        // No productId is fabricated. A catalogue and clinician specification are future work.
        return orders.save(order);
    }

    @Transactional
    public void acknowledgePublished(String orderId) {
        LabOrder order = orders.findLockedByOrderId(orderId)
                .orElseThrow(() -> new ResourceNotFoundException("Lab order not found"));
        // The consumer may already have completed the workflow before Kafka acknowledges.
        if (order.getStatus() == LabOrder.Status.QUEUED) {
            order.setStatus(LabOrder.Status.PUBLISHED);
            order.setPublishedAt(Instant.now());
        }
    }

    @Transactional
    public void processReceivedEvent(LabOrderEvent event) {
        if (event == null || event.orderId() == null || event.orderId().isBlank()
                || event.treatmentId() == null || event.treatmentType() == null
                || event.treatmentType().isBlank())
            throw new IllegalArgumentException("Invalid lab order event");

        LabOrder order = orders.findLockedByOrderId(event.orderId())
                .orElseThrow(() -> new ResourceNotFoundException("Unknown lab order"));
        if (!Objects.equals(order.getTreatmentId(), event.treatmentId())
                || !Objects.equals(order.getTreatmentType(), event.treatmentType()))
            throw new IllegalArgumentException("Lab order event does not match the persisted request");
        if (order.getStatus() == LabOrder.Status.LAB_WORKFLOW_COMPLETED) return;
        if (order.getStatus() != LabOrder.Status.QUEUED
                && order.getStatus() != LabOrder.Status.PUBLISHED)
            throw new WorkflowConflictException("Lab request is already being processed");

        order.setStatus(LabOrder.Status.PROCESSING);
        if (order.getPublishedAt() == null) order.setPublishedAt(Instant.now());

        // The BPMN process is synchronous here; Camunda and JPA share the Spring
        // transaction. Delegate errors roll back both the status and the process start.
        runtimeService.createMessageCorrelation("LabProcessStartMessage")
                .setVariable("orderId", order.getOrderId())
                .setVariable("treatmentId", order.getTreatmentId())
                .setVariable("treatmentType", order.getTreatmentType())
                .correlateStartMessage();
    }

    @Transactional
    public void completeSimulatedLabWorkflow(String orderId) {
        LabOrder order = orders.findLockedByOrderId(orderId)
                .orElseThrow(() -> new ResourceNotFoundException("Lab order not found"));
        if (order.getStatus() != LabOrder.Status.PROCESSING)
            throw new WorkflowConflictException("Lab workflow must be processing to complete");
        order.setStatus(LabOrder.Status.LAB_WORKFLOW_COMPLETED);
        order.setCompletedAt(Instant.now());
    }
}
