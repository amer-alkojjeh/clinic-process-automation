package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.service.LabOrderService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

/**
 * Save an order in the same database transaction as BPMN progression.
 * The scheduled publisher sends committed requests; do not emit Kafka messages
 * from within the Camunda transaction.
 */
@Component("orderProducts")
public class OrderProducts implements JavaDelegate {
    private final LabOrderService orders;

    public OrderProducts(LabOrderService orders) { this.orders = orders; }

    @Override
    public void execute(DelegateExecution execution) {
        Object rawTreatment = execution.getVariable("treatmentId");
        if (!(rawTreatment instanceof Number number))
            throw new IllegalStateException("Lab order requires treatmentId process variable");

        LabOrder order = orders.requestForTreatment(number.longValue());
        execution.setVariable("orderId", order.getOrderId());
        // Retain original BPMN routing (the special-treatment loop).
        // A subsequent business milestone should determine the meaning of this route.
        execution.setVariable("cancelled", true);
    }
}
