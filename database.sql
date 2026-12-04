CREATE DATABASE IF NOT EXISTS customer_support_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE customer_support_db;

CREATE TABLE IF NOT EXISTS customers (
  customer_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(254) NOT NULL,
  password VARCHAR(255) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (customer_id),
  UNIQUE KEY uq_customers_email (email)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS admins (
  admin_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  username VARCHAR(80) NOT NULL,
  password VARCHAR(255) NOT NULL,
  PRIMARY KEY (admin_id),
  UNIQUE KEY uq_admins_username (username)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS agents (
  agent_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(254) NOT NULL,
  password VARCHAR(255) NOT NULL,
  PRIMARY KEY (agent_id),
  UNIQUE KEY uq_agents_email (email)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS conversations (
  conversation_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  customer_id INT UNSIGNED NOT NULL,
  status ENUM('Active', 'Escalated', 'Resolved') NOT NULL DEFAULT 'Active',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (conversation_id),
  KEY ix_conversations_customer (customer_id, created_at),
  CONSTRAINT fk_conversations_customer FOREIGN KEY (customer_id)
    REFERENCES customers (customer_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS messages (
  message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  conversation_id INT UNSIGNED NOT NULL,
  sender ENUM('customer', 'bot', 'agent') NOT NULL,
  message_text TEXT NOT NULL,
  detected_intent VARCHAR(40) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (message_id),
  KEY ix_messages_conversation (conversation_id, created_at),
  CONSTRAINT fk_messages_conversation FOREIGN KEY (conversation_id)
    REFERENCES conversations (conversation_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS support_tickets (
  ticket_id VARCHAR(32) NOT NULL,
  conversation_id INT UNSIGNED NOT NULL,
  customer_id INT UNSIGNED NOT NULL,
  assigned_agent_id INT UNSIGNED NULL,
  issue_description TEXT NOT NULL,
  priority ENUM('Low', 'Medium', 'High') NOT NULL DEFAULT 'Low',
  status ENUM('Open', 'In Progress', 'Resolved') NOT NULL DEFAULT 'Open',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (ticket_id),
  KEY ix_tickets_status_priority (status, priority),
  KEY ix_tickets_agent (assigned_agent_id, status),
  KEY ix_tickets_customer (customer_id, created_at),
  CONSTRAINT fk_tickets_conversation FOREIGN KEY (conversation_id)
    REFERENCES conversations (conversation_id) ON DELETE CASCADE,
  CONSTRAINT fk_tickets_customer FOREIGN KEY (customer_id)
    REFERENCES customers (customer_id) ON DELETE CASCADE,
  CONSTRAINT fk_tickets_agent FOREIGN KEY (assigned_agent_id)
    REFERENCES agents (agent_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS faq (
  faq_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  question VARCHAR(500) NOT NULL,
  answer TEXT NOT NULL,
  intent VARCHAR(40) NOT NULL,
  PRIMARY KEY (faq_id),
  KEY ix_faq_intent (intent)
) ENGINE=InnoDB;

INSERT INTO faq (question, answer, intent)
SELECT 'How do I reset my password?', 'For your security, use the “Forgot password” option on the sign-in page to receive a password reset link.', 'password_reset'
WHERE NOT EXISTS (SELECT 1 FROM faq WHERE intent = 'password_reset');
INSERT INTO faq (question, answer, intent)
SELECT 'How can I track my order?', 'Please share your order number (never your payment details). A support agent can check the latest account-specific tracking information.', 'order_tracking'
WHERE NOT EXISTS (SELECT 1 FROM faq WHERE intent = 'order_tracking');
INSERT INTO faq (question, answer, intent)
SELECT 'When will my order be delivered?', 'Delivery timing depends on the item and destination. Share your region or ask for an agent to check a specific order.', 'delivery_information'
WHERE NOT EXISTS (SELECT 1 FROM faq WHERE intent = 'delivery_information');
INSERT INTO faq (question, answer, intent)
SELECT 'How do I request a refund?', 'Tell us your order number and a brief reason. Our support team can review the refund options for your order.', 'refund_request'
WHERE NOT EXISTS (SELECT 1 FROM faq WHERE intent = 'refund_request');
