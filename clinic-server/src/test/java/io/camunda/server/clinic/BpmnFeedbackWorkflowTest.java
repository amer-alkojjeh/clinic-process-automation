package io.camunda.server.clinic;

import org.junit.jupiter.api.Test;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.InputStream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;

class BpmnFeedbackWorkflowTest {

    private static final String BPMN_NAMESPACE = "http://www.omg.org/spec/BPMN/20100524/MODEL";

    @Test
    void patientFeedbackIsAUserTaskAfterTheAppointmentActivity() throws Exception {
        Document document = loadBpmn();
        assertNodeType(document, "userTask", "Task_12r8s1p");
        assertSequenceFlowTarget(document, "SequenceFlow_12b5rsj", "Task_12r8s1p");
    }

    @Test
    void clinicFeedbackNotificationUsesTheSpringDelegate() throws Exception {
        Document document = loadBpmn();
        NodeList tasks = document.getElementsByTagNameNS(BPMN_NAMESPACE, "serviceTask");
        for (int i = 0; i < tasks.getLength(); i++) {
            Element task = (Element) tasks.item(i);
            if ("Task_06o5dkq".equals(task.getAttribute("id"))) {
                assertEquals("${sendFeedbackForm}", task.getAttributeNS("http://camunda.org/schema/1.0/bpmn", "delegateExpression"));
                return;
            }
        }
        throw new AssertionError("Feedback notification service task not found");
    }

    private Document loadBpmn() throws Exception {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        try (InputStream stream = getClass().getResourceAsStream("/processes/dentist_bpmn.bpmn")) {
            assertNotNull(stream, "BPMN deployment resource should be available on the test classpath");
            return factory.newDocumentBuilder().parse(stream);
        }
    }

    private void assertNodeType(Document document, String type, String id) {
        NodeList nodes = document.getElementsByTagNameNS(BPMN_NAMESPACE, type);
        for (int i = 0; i < nodes.getLength(); i++) {
            Element node = (Element) nodes.item(i);
            if (id.equals(node.getAttribute("id"))) {
                return;
            }
        }
        throw new AssertionError("Expected BPMN " + type + " not found: " + id);
    }

    private void assertSequenceFlowTarget(Document document, String id, String expectedTarget) {
        NodeList flows = document.getElementsByTagNameNS(BPMN_NAMESPACE, "sequenceFlow");
        for (int i = 0; i < flows.getLength(); i++) {
            Element flow = (Element) flows.item(i);
            if (id.equals(flow.getAttribute("id"))) {
                assertEquals(expectedTarget, flow.getAttribute("targetRef"));
                return;
            }
        }
        throw new AssertionError("BPMN sequence flow not found: " + id);
    }
}
