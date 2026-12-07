package io.camunda.server.clinic.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.dto.LabOrderEvent;
import io.camunda.server.clinic.repository.LabOrderRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.concurrent.TimeUnit;

/** At-least-once dispatch from committed rows; duplicate Kafka deliveries are deduplicated. */
@Component
public class LabOrderPublisher {
    private static final Logger log = LoggerFactory.getLogger(LabOrderPublisher.class);
    private static final String TOPIC = "order-topic";
    private final LabOrderRepository orders;
    private final LabOrderService workflow;
    private final KafkaTemplate<String, String> kafka;
    private final ObjectMapper json;

    public LabOrderPublisher(LabOrderRepository orders, LabOrderService workflow,
                             KafkaTemplate<String, String> kafka, ObjectMapper json) {
        this.orders = orders;
        this.workflow = workflow;
        this.kafka = kafka;
        this.json = json;
    }

    @Scheduled(initialDelayString = "${clinic.lab.publisher-initial-delay-ms:3000}",
               fixedDelayString = "${clinic.lab.publisher-delay-ms:2000}")
    public void publishQueuedOrders() {
        for (LabOrder order : orders.findTop20ByStatusOrderByCreatedAtAsc(LabOrder.Status.QUEUED)) {
            try {
                String payload = json.writeValueAsString(
                        new LabOrderEvent(order.getOrderId(), order.getTreatmentId(), order.getTreatmentType()));
                kafka.send(TOPIC, order.getOrderId(), payload).get(10, TimeUnit.SECONDS);
                workflow.acknowledgePublished(order.getOrderId());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                log.warn("Lab request publisher interrupted for orderId={}", order.getOrderId(), e);
                return;
            } catch (Exception e) {
                // Keep the durable row QUEUED; the next scheduled cycle retries.
                // An acknowledged message can be delivered twice on crash/retry.
                log.warn("Lab request delivery deferred for orderId={}: {}",
                        order.getOrderId(), e.toString());
            }
        }
    }
}
