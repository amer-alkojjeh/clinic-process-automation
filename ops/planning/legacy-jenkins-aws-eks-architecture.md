# Legacy CI/CD and AWS EKS architecture plan

> Historical architecture diagram retained for project documentation on the CI verification branch. This is not the repository landing page and does not establish that the infrastructure is currently deployed.

## Architecture

```markdown           
                +---------------------------------------------------------------+
                |                         GitHub Repository                     |
                +---------------------------+-----------------------------------+
                                            |
                                            | webhook
                                            ▼
                +---------------------------------------------------------------+
                |                      Nginx (Reverse Proxy / Ingress)          |
                +---------------------------+-----------------------------------+
                                            |
                                            +----------------------------+
                                            |                            |
                                    +-------▼-------+            +-------▼-------+
                                    | Jenkins CI    |            |  AWS ECR      |
                                    | - Run Tests   |            |  (Docker      |
                                    | - Build &     |            |   Registry)   |
                                    |   Push Images |            +---------------+
                                    +-------+-------+
                                            |
                                            | Deploy Docker Images
                                            ▼
                +---------------------------------------------------------------+
                |                 AWS EKS Kubernetes Cluster                    |
                |                                                               |
                |  +---------------------+   +---------------------+            |
                |  | Deployment:         |   | Deployment:         |            |
                |  | Camunda BPM Server  |   | Client Service      |            |
                |  | (Spring Boot)       |   | (Spring Boot + UI)  |            |
                |  +---------------------+   +---------------------+            |
                |                                                               |
                |  +---------------------+   +---------------------+            |
                |  | Deployment:         |   | Deployment:         |            |
                |  | Kafka Broker(s)     |   | Zookeeper           |            |
                |  | (Containers)        |   | (Containers)        |            |
                |  +---------------------+   +---------------------+            |
                |                                                               |
                |  +---------------------+                                      |
                |  | Deployment:         |                                      |
                |  | PostgreSQL          |                                      |
                |  | (StatefulSet + PV)  |                                      |
                |  +---------------------+                                      |
                |                                                               |
                |  +---------------------------------------------------------+  |
                |  | Services: Internal Service Communication & Kafka Topics |  |
                |  +---------------------------------------------------------+  |
                +---------------------------------------------------------------+
                                             ▲
                                             │
                                    Local developer
                                    triggers GitHub push
                                             │
                         +-------------------------------------------+
                         | Local Development (docker-compose)        |
                         +-------------------------------------------+
                         | Camunda BPM Server (Spring Boot)          |
                         | Client Service (Spring Boot + HTML/CSS/JS)|
                         | Kafka + Zookeeper (Container)             |
                         | PostgreSQL (Container)                    | 
                         +-------------------------------------------+

```
