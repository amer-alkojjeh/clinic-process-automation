package io.camunda.server.clinic;

import org.junit.jupiter.api.Test;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.InputStream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;

class BpmnGatewayConditionsTest {

    private static final String BPMN_NAMESPACE = "http://www.omg.org/spec/BPMN/20100524/MODEL";

    @Test
    void acceptanceAndRejectionUseOppositeConditions() throws Exception {
        assertEquals("${accept==true}", conditionFor("SequenceFlow_1kmn9dl"));
        assertEquals("${accept!=true}", conditionFor("SequenceFlow_0hm083p"));
    }

    private String conditionFor(String flowId) throws Exception {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        try (InputStream stream = getClass().getResourceAsStream("/processes/dentist_bpmn.bpmn")) {
            assertNotNull(stream, "BPMN deployment resource should be available on the test classpath");
            Document document = factory.newDocumentBuilder().parse(stream);
            NodeList flows = document.getElementsByTagNameNS(BPMN_NAMESPACE, "sequenceFlow");
            for (int i = 0; i < flows.getLength(); i++) {
                Element flow = (Element) flows.item(i);
                if (flowId.equals(flow.getAttribute("id"))) {
                    NodeList conditions = flow.getElementsByTagNameNS(BPMN_NAMESPACE, "conditionExpression");
                    assertEquals(1, conditions.getLength(), "Expected one condition for " + flowId);
                    return conditions.item(0).getTextContent().trim();
                }
            }
            throw new AssertionError("BPMN sequence flow not found: " + flowId);
        }
    }
}
