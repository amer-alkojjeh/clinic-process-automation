package io.camunda.server.clinic.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.camunda.server.clinic.dto.LabOrderEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.support.KafkaHeaders;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

@Component
public class LabOrderListener {
    private static final Logger log = LoggerFactory.getLogger(LabOrderListener.class);
    private final LabOrderService orders;
    private final ObjectMapper objectMapper;

    public LabOrderListener(LabOrderService orders, ObjectMapper objectMapper) {
        this.orders = orders;
        this.objectMapper = objectMapper;
    }

    @KafkaListener(topics = "order-topic", groupId = "lab")
    public void receive(String payload,
                        @Header(KafkaHeaders.RECEIVED_PARTITION) int partition,
                        @Header(KafkaHeaders.OFFSET) long offset) {
        LabOrderEvent event;
        try {
            event = objectMapper.readValue(payload, LabOrderEvent.class);
        } catch (JsonProcessingException e) {
            // Propagate to Spring Kafka error handling; never acknowledge invalid
            // messages as successfully processed.
            throw new IllegalArgumentException("Invalid Kafka lab order payload", e);
        }
        orders.processReceivedEvent(event);
        log.info("Consumed lab workflow event orderId={} partition={} offset={}",
                event.orderId(), partition, offset);
    }
}
