INSERT INTO users (username, email, password_hash, role, created_at) VALUES
  ('alice', 'alice@example.test', 'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'user',  0),
  ('bob',   'bob@example.test',   'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'user',  0),
  ('admin', 'admin@example.test', 'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'admin', 0);
