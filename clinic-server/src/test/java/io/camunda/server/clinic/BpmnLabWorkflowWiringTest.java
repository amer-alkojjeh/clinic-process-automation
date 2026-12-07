package io.camunda.server.clinic;

import org.junit.jupiter.api.Test;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;
import javax.xml.parsers.DocumentBuilderFactory;
import static org.junit.jupiter.api.Assertions.*;

class BpmnLabWorkflowWiringTest {
    @Test
    void orderingAndCompletionUseSpringManagedDelegates() throws Exception {
        var factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        try (var stream = getClass().getResourceAsStream("/processes/dentist_bpmn.bpmn")) {
            assertNotNull(stream);
            NodeList tasks = factory.newDocumentBuilder().parse(stream)
                    .getElementsByTagNameNS("http://www.omg.org/spec/BPMN/20100524/MODEL", "serviceTask");
            boolean ordered = false, completed = false;
            for (int i = 0; i < tasks.getLength(); i++) {
                Element task = (Element) tasks.item(i);
                if ("order_product".equals(task.getAttribute("id"))) {
                    assertEquals("${orderProducts}", task.getAttributeNS(
                            "http://camunda.org/schema/1.0/bpmn", "delegateExpression"));
                    ordered = true;
                }
                if ("Task_0rk8z1b".equals(task.getAttribute("id"))) {
                    assertEquals("${labWorkflowCompletion}", task.getAttributeNS(
                            "http://camunda.org/schema/1.0/bpmn", "delegateExpression"));
                    completed = true;
                }
            }
            assertTrue(ordered && completed);
        }
    }
}
