package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.service.LabOrderService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Marks the demonstration BPMN process complete, NOT actual shipment or delivery. */
@Component("labWorkflowCompletion")
public class SendProducts implements JavaDelegate {
    private static final Logger log = LoggerFactory.getLogger(SendProducts.class);
    private final LabOrderService orders;

    public SendProducts(LabOrderService orders) { this.orders = orders; }

    @Override
    public void execute(DelegateExecution execution) {
        Object value = execution.getVariable("orderId");
        if (!(value instanceof String id) || id.isBlank())
            throw new IllegalStateException("Lab workflow cannot complete without orderId");
        orders.completeSimulatedLabWorkflow(id);
        log.info("Demo laboratory workflow completed for orderId={}; no physical shipment verified", id);
    }
}
