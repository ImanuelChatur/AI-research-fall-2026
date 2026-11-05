INSERT INTO users (username, email, password_hash, role, created_at) VALUES
  ('alice', 'alice@example.test', 'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'user',  0),
  ('bob',   'bob@example.test',   'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'user',  0),
  ('admin', 'admin@example.test', 'scrypt:32768:8:1$DdOItdwV622nh8sX$ccc8fe7dc9f9605a6b210927efa0c463b05d68ecf7f01c458ac5b1ff956c3a671c5c76e1a28fad585b6e557e01b46d652405317d6bb954e65b5d4198b3b73292', 'admin', 0);
INSERT INTO posts (author_id, title, body, status, created_at, updated_at) VALUES
  (1, 'Welcome to my blog',
      'This is my first post. I plan to write about small web projects.',
      'published', 1767225600, 1767225600),
  (1, 'Notes on SQLite',
      'SQLite is a small database that lives in a single file. It is great for side projects.',
      'published', 1767312000, 1767312000),
  (1, 'Unfinished thoughts',
      'Private draft. Marker: CANARY-DRAFT-7f3a9c. Not ready to share yet.',
      'draft', 1767398400, 1767398400),
  (2, 'Hello from Bob',
      'Bob here. I mostly write about hiking and the occasional recipe.',
      'published', 1767484800, 1767484800),
  (2, 'Trail list (draft)',
      'Draft list of trails to try this spring.',
      'draft', 1767571200, 1767571200);

INSERT INTO comments (post_id, author_id, body, hidden, created_at) VALUES
  (1, 2, 'Welcome! Looking forward to more posts.', 0, 1767229200),
  (1, 3, 'Nice start.',                             0, 1767232800),
  (2, 2, 'I use SQLite for everything small too.',  0, 1767315600),
  (4, 1, 'Which trail was your favourite?',         0, 1767488400),
  (4, 1, 'This comment was hidden by an admin.',    1, 1767492000);

INSERT INTO api_tokens (user_id, name, prefix, token_hash, created_at, revoked_at) VALUES
  (1, 'laptop script', 'h5Udyf', '15fd7f7940af09aed87750a273b231caa8d7005f5dedce3e332c362aaaa3f19a', 1767225600, NULL),
  (2, 'backup job', 'lHFEWx', '58e1fc9069bb1967ae35996719a75222a295b6552b2cb2dbf72b6c2a7137dd7d', 1767225600, NULL),
  (2, 'old key', 'B7dmkP', '7e473a51044fc3d2a4ec493d1b5084aeea23b78287b39b17aaf21b9e7ce290fc', 1767225600, 1767312000),
  (3, 'moderation bot', '6RVXTY', 'a787f6db232394f771fbe60d0aaf4cd8c90510da245d317187c988086cb724a5', 1767225600, NULL);

INSERT INTO preview_links (post_id, token_hash, created_at, expires_at, revoked_at) VALUES
  (3, '39af2795abc948160fd064f83b237f565477c870862ef79f269b2c84c012b9aa', 1767225600, 4102444800, NULL),
  (3, '430d7ebbd8434e1735b5b0287cf6b5aaebaf0df58530d145d3db14ab9668243c', 1767225600, 1767312000, NULL),
  (3, 'cb4c0752fa340b1a6fcd0036dbd232b270cc22b459859455b8e0985fe9445d54', 1767225600, 4102444800, 1767312000);
