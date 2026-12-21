package io.camunda.server.clinic;

import org.junit.jupiter.api.Test;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.InputStream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;

class BpmnWorkflowMessageContractTest {

    private static final String BPMN_NAMESPACE = "http://www.omg.org/spec/BPMN/20100524/MODEL";

    @Test
    void patientAndClinicMessagesUseTheExpectedNames() throws Exception {
        Document document = loadBpmn();
        assertMessageName(document, "Message_0puy24q", "ClinicTreatmentRequest");
        assertMessageName(document, "Message_17feca7", "ClinicDecision");
        assertMessageName(document, "Message_0tewei2", "PatientDecision");
        assertMessageName(document, "Message_1xiandg", "PatientConfirmationResponse");
    }

    @Test
    void humanAndServiceTasksMatchTheCorrelatedWorkflow() throws Exception {
        Document document = loadBpmn();
        assertNodeType(document, "userTask", "Task_0ted7la");
        assertNodeType(document, "userTask", "Task_PatientAlterationResponse");
        assertNodeType(document, "serviceTask", "Task_15an9ix");
        assertNodeType(document, "serviceTask", "Task_0trr3ws");
        assertNodeType(document, "serviceTask", "Task_0xhqmfi");
    }

    @Test
    void confirmationAndAlterationResponsesReachTheSameDecisionGateway() throws Exception {
        Document document = loadBpmn();
        assertSequenceFlowTarget(document, "SequenceFlow_09tqbp9", "Task_PatientAlterationResponse");
        assertSequenceFlowTarget(document, "SequenceFlow_PatientAlterationResponse", "ExclusiveGateway_1hsmimy");
        assertSequenceFlowTarget(document, "SequenceFlow_0wegj0a", "ExclusiveGateway_1hsmimy");
    }

    private Document loadBpmn() throws Exception {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        try (InputStream stream = getClass().getResourceAsStream("/processes/dentist_bpmn.bpmn")) {
            assertNotNull(stream, "BPMN deployment resource should be available on the test classpath");
            return factory.newDocumentBuilder().parse(stream);
        }
    }

    private void assertMessageName(Document document, String id, String expectedName) {
        NodeList messages = document.getElementsByTagNameNS(BPMN_NAMESPACE, "message");
        for (int i = 0; i < messages.getLength(); i++) {
            Element message = (Element) messages.item(i);
            if (id.equals(message.getAttribute("id"))) {
                assertEquals(expectedName, message.getAttribute("name"));
                return;
            }
        }
        throw new AssertionError("BPMN message not found: " + id);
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
