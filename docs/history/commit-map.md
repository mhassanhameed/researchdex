# Commit map: earlier history → current history

The repository's history was moved to a new repository on 12 Dec 2026. Commit hashes quoted
in the history documents, in `docs/stages/STATUS.md` and in the names of the `images-*` tags
refer to the earlier history (archived as `mhassanhameed/researchdex-archive`). This table maps
each earlier commit on the kept branches to its commit in the current history.
Commits that existed only on feature branches (squash-merged through pull requests) were not
carried over; they remain readable in the archive.

| Date | Earlier commit | Current commit | Subject (current) |
|---|---|---|---|
| 2026-10-18 | `444662798db1634e7eb45e6a1ba2cd28fdb60872` | `444662798db1634e7eb45e6a1ba2cd28fdb60872` | chore: initial foundation of researchdex |
| 2026-10-18 | `c1b93af3ad78fe9a9bfd532a4ebfa9e61622dbb9` | `c1b93af3ad78fe9a9bfd532a4ebfa9e61622dbb9` | chore: mark day 1 foundation complete |
| 2026-10-18 | `e644d59fb93e568e0b980427c42bc09c6adc7819` | `55b25e3f2d46434cf06003b6a62189fbece37d1d` | Merge pull request #1 from mhassanhameed/hassan/infra-foundation |
| 2026-11-08 | `de43a20086dfb58854ee87f9dc9c16d90be80ba0` | `1e18bf251177be7c92ba00f7a28db73c177f0b4a` | chore: add development setup and blueprint v2 |
| 2026-11-09 | `043da1eb4b14170cc3e8f7473a7248ab1a613319` | `659b99b5dc445d34e6f0a239846338f241036fa7` | feat(eval): generate SynthPaper cases from real experiment runs |
| 2026-11-09 | `0c7a2e692f6d527f858de2bc27317d0bd1698820` | `f3a96f636ffd44be6f1c0f9ffdc42fe359a847b0` | chore: untrack personal settings, follow settings for test Redis, run CI on stage branches |
| 2026-11-09 | `2f027496fcea75cc3f177a6f9bdfd319d9f18fae` | `42e47b2ccfb4beda12f7f2faec5b816e6a755ae8` | feat: restore Session 2 (event store, stream, DB models, migration, tests) |
| 2026-11-09 | `30ce988159353dc8598dd613251f1d1d61332872` | `51e2fa706a31c36ecac0d47abe2fd5e38c8547bb` | feat(ingest): verify model quotes against the cited PDF page |
| 2026-11-09 | `37d6f29b7b214c37003bae8fad64d521b67d30e0` | `13bea9bb981fdfb080b757af7239a289dac95843` | feat(ui): add login, study list, upload and live study screens |
| 2026-11-09 | `5b9fa27b87943be3334936bde51194f59da8ced6` | `c1e007964fdf978c7a7516e8c72c1ccfe2cf34da` | feat(ingest): add artifact store, PDF upload and arXiv import |
| 2026-11-09 | `5fecf0c7fe4d04b1db6ec2807a1d85f253d87053` | `5d6923251cb76735cc9a342bcfd088ac0bc8f55d` | fix(web): show validation errors under the matching form field |
| 2026-11-09 | `6330f628ee46b1f7c41780634d812cb76cd144a2` | `a887297be658bdc9f13448650a8db3c0a657ad93` | Merge pull request #3 from mhassanhameed/chore/restore-session2 |
| 2026-11-09 | `683ed57f9ed3a478d7821c6b54bcaca37b199304` | `79f970376cce5c9bdf396359edfc397eaca11a66` | docs: move to single-developer workflow and blueprint v2.1 |
| 2026-11-09 | `6a9cad33c12f541e536de73f1b0c9d1151fef5f3` | `49c90fdd9f060b35ae9e1c3556b0273dee2de408` | docs(adr): record the decisions for Stage 1 |
| 2026-11-09 | `6c15bb6aa1fb70043470b843abe301faf56a0045` | `f565ceade4c6700e5d4945dc910fc4d9df007cc7` | fix(stage-1): resolve review and audit findings |
| 2026-11-09 | `6e8441e55b57053fc86e6804e09f2e1009868e7f` | `a2fde4e37fbf43fb62df274b3b0ebdf8572500b5` | fix(ci): make local integration tests impossible to skip silently |
| 2026-11-09 | `6f3c65d662c676cd516cfcc3a8679552efeb554b` | `d4174daaa44c08043cc567bd0873c835ed4521bc` | test(e2e): cover the study journey on Chromium and WebKit |
| 2026-11-09 | `737127240686d64d15a904d04820ad016f664e67` | `d1af058e706a37fc8ada627aae57de9cfa4e98b1` | docs(stage-1): record checkpoint after auth slice |
| 2026-11-09 | `75a37de5c4c28332a16f1298199673b31804a922` | `406b6443f8caf3d6860a57f228387eb0af91919d` | Merge pull request #4 from mhassanhameed/stage/1-foundation |
| 2026-11-09 | `8ca02ff49ddec84f928349d1bbe77a0216b23094` | `80dd85ea6836e8c6db04af2e0b7795ff42182cab` | feat(compute): parse untrusted PDFs in an isolated child process |
| 2026-11-09 | `99a396741c240ab79c82d53b5e9ca608e5b4e547` | `cddcc8588feccafbe95f2d63166edcf61575fd16` | feat(ui): scaffold the frontend with typed API and event reducer |
| 2026-11-09 | `a5f878ae1f4e4f09b195cef37c6ba9ae6b8c3d5a` | `02590ede33d354027106ec72d92dba3ca3dca725` | Merge pull request #2 from mhassanhameed/chore/dev-setup |
| 2026-11-09 | `b2678c1fd6c2133269e20b13bd791e7fdf9be2fe` | `946e786f24069fea4dd4fe714c20c5131f607ed0` | feat(db): add schema v2 for accounts, studies and revisions |
| 2026-11-09 | `ba73159e1afe5e5abbcebba19caec7f0c8e2ca0b` | `22b2414489c4ac012c8bbfa8ffd1bcc0231cd953` | feat(auth): add invite-only accounts and server-side sessions |
| 2026-11-09 | `be7d05fce4319d73bca6a0b0ba9f1aab1db1daf2` | `de21b0fdf0508f875c23feca132da5ae08b8f10d` | feat(studies): add worker, reconciler and simulated pipeline |
| 2026-11-09 | `bf47190caa3ebbcf198b0e4a2f8f680899b3c60a` | `8da9088f13ed702dd565e080fc2b51ad25330c4c` | docs(stage-1): add the stage report |
| 2026-11-09 | `c1394a90a65a0852d082e3b4156dd80b6bf74472` | (none: the commit changed only local tool settings) |  |
| 2026-11-09 | `d3ba0ccd32bb542db291b85da3730ac937d5ce13` | `e5b72c253c84f1410a29a69b54984925403e6d28` | feat(llm): add the gateway with recordings, cost ledger and spend cap |
| 2026-11-09 | `e0d63b333fd4f095f27e90dc5aa71841dc458d30` | `6a9d1889187aefa306b34ea6a6f49c37ff5616ed` | feat(db): add the paper-understanding schema and Extractor contracts |
| 2026-11-09 | `f36d5241a6b597743e0bf0272165743029d50ea7` | `2196e0e9d08cb567a9db971ea68106cbb4008f00` | chore(ci): ban process execution outside compute and add browser CI |
| 2026-11-10 | `08e8dda6a6302917f7e33098c029c680a38c665b` | `aeb7220addbb098a0e8e3ccfe3e21e0b9d5fecd3` | Merge pull request #5 from mhassanhameed/stage/2-paper-understanding |
| 2026-11-10 | `0932eb92638b5268be5204d0f715f7fbf8b9c091` | `e1eb0ba508204577ebc1ecfdd63879b0d4b511a3` | fix(stage-2): resolve review, security and science audit findings |
| 2026-11-10 | `0c23539bd8e70e9f451f9314902310baa34d77da` | `978cdb6358537863e4652044188d5c91eff8ab6e` | feat(llm): record CC1, CC2, CC3, CC5 and grounding extractions |
| 2026-11-10 | `1171a06d2e0e5f190a9c83effb508bfee4d96c8e` | `0183b1df955a4ec0e6875af3705ad09fae193885` | feat(spec): extract the Method Spec and ledger with code-checked provenance |
| 2026-11-10 | `17a2e11a59224a0b0414db88e428de9378bf6574` | `acfc0dbbc5ad9eebb2075cc45336bc2c75e8880a` | feat(web): show the evidence, ledger and targets, and confirm targets |
| 2026-11-10 | `4ab80c41525b8dc61fe3ba62139497edd2de3c2e` | `aa8b0d78ab7a1377384e8a6a0aef003fcd5028f5` | feat(studies): run real Studies through ingestion and extraction |
| 2026-11-10 | `4d3d48964b16beb1742f3d13aff7a318c35edb2f` | `eb9b4a95aec17a674468a781b64591a9996c77cb` | feat(ingest): digitise vector figures and read table numbers |
| 2026-11-10 | `6d021fd7d48d9bcbeb5142eb4246429ce8f4e60f` | `71af0297a096ccbf724c4745323cbb55f7d98a82` | docs(stage-2): record the CC5 rebuild, new spend and open Stage 4 questions |
| 2026-11-10 | `74648f33b938e2aff300cb7cba5d74ff10c8825f` | `31f799c255e942275be22c1d42f451391d032fa5` | fix(eval): give the CC5 fabricated control room to fail |
| 2026-11-10 | `7d7b6e0b4e036a9a56aaf08025043fbba3f03a0f` | `fb21982eec3636bc6d5a0cec6cedaa12ce2b7526` | docs(stage-2): record the close-out checks and re-audit results |
| 2026-11-10 | `81f0b1294415b440966c2599e7b34f63c58cd809` | `db046dd01383ee19c3864eb8d77c65c18073e0d5` | docs: define paper_class and move unit checks to the Stage 3 backlog |
| 2026-11-10 | `8816a1678e30f633cde2688c18cb72bc0b7f46f9` | `11790785a44adf8957b3fce6f3025a44017a477f` | feat(api): serve the checked understanding and confirm targets |
| 2026-11-10 | `a5c5e6bd5ef3af224cf8d02aff909ac7251bfa42` | `57177dcef918f3a60797a5e82fd532b6100c9ebf` | fix(spec): close the gaps found by the re-review and science re-audit |
| 2026-11-10 | `be9583057dfb0a1fe9fe9439025064bfa52646c1` | `d841ff96c25559275ecc35326d9b2df77d189111` | docs(stage-2): add the stage report |
| 2026-11-12 | `28a8e98e84d2ca40538b8124891d1c5257ed7215` | `a5cccdb932b60585c498201a6f45b78c4dc9bfb4` | Stage 4: comparison, classification, diagnosis v1, report (#7) |
| 2026-11-12 | `752501b7142b084171aa414ccb58d86c022368d3` | `7d463ad774b42681a9ebbd74845dd8adb9da844d` | Stage 3: experiment generation and controlled execution (#6) |
| 2026-11-13 | `c230cc05c10701c57bf62e026f9e482150a92c46` | `f8e37a963f0f98aef4a7118ddc43623ecb917dd5` | Stage 5: inference and the closed loop (#8) |
| 2026-11-14 | `3b12663e82d0c505c7bf86cef346bfb7ba1dbe6b` | `b6a1c0d687c8fbfbc8d633fa39b8764ba1e9ac00` | feat(compare): verdict policy 1.3, scoped classification; CC4 under both rules |
| 2026-11-14 | `4b7c159f5317a2ca58864823760ebba03d0543a8` | `78980611d2aa17beeccffb21878d079e5b726542` | Stage 6: scale and depth (#9) |
| 2026-11-14 | `585cce330ed40629531aab91aef4b28a0bb3c675` | `9a4c1245c73e23d1252ccd8660b2d68e40edfbec` | fix(ingest): a fuzzy quote match no longer swallows the previous word; CC4 scoped re-record |
| 2026-11-14 | `591f4b1f5716355f250f07af73a55bbe62930a67` | `d2cf37bdb216da9265093d85fa56bb05cf4daf10` | docs(stage-7): Slice 0 results and the Stage 7 plan for review |
| 2026-11-14 | `bdc8e5622be60e7e0b5885bf6f5758993c68f9d3` | `bc6affd1cab3a32744e23fee309ec82d1c73c27e` | feat(studies): hard post-pilot stop gate; operator provenance (Stage 7 Slice 0) |
| 2026-11-14 | `bec67b9c941ff6481169a8e41cbe0ea6c5121122` | `fb607d1ff660939aa5fd0bc9e77a52e6b1fb21bb` | feat(spec): approved scope focuses extraction; fix(studies): re-audit N-1..N-4 |
| 2026-11-14 | `cccfcee5ac3f6d585f1da71ab7571ddc6dcf17d7` | `de43457cf266495dc62cf9a5035de7861ae10377` | chore: ignore Playwright MCP output |
| 2026-11-14 | `f427958a9009cb137138b15a0c1e8de90ea39fe0` | `e450a5b0ee937ff61678436ac95dbd5af0d783c8` | docs: Stage 6 merged (PR #9) (#10) |
| 2026-11-16 | `2b853a5eab1701c04c36cfc3290cb9cb2aa2c2b6` | `ee7c006ed53fc04ef3828a56fdbfd267abdf321d` | fix(compute): worker sees images, dataset cache and Coder recordings; start-up check names missing paths |
| 2026-11-16 | `39c6b3c2163e75ec118fed5cf527aaa05957f12b` | `cc09b82e478365ac17de81f6d001b6e21d81c66f` | docs(stage-7): Slice 1 done (make check green) |
| 2026-11-16 | `8f4392c2cb8e3a62575574864f5d7051b9b28a77` | `c4e43374bfdca21e7bb9d6a25087b512f4906e9b` | feat(web): admin Ops page with the compute kill switch (Stage 7 Slice 1) |
| 2026-11-16 | `c7cf3f8eff80c594cd7875324c422ce45c38f487` | `bbf159d87728c630cc64e9a542bcc3a5309ea40c` | feat(ops): public-deployment hardening (Stage 7 Slice 1, backend) |
| 2026-11-16 | `ef91ef2f5395fea7a2f93bd3cff82a1c442de3a6` | `454ca038b12edce7e0e5b267f92d4648c41a030b` | docs(stage-7): CC1 browser walkthrough passes; record the 16 Nov decisions |
| 2026-11-17 | `019fecd86e0da75ca2058744609ba66ab3790678` | `33a61cb579215a686d6f270cd31f8c43afe193f3` | docs(stage-7): Lab browser check outcome and your answers of 17 Nov |
| 2026-11-17 | `01c4fef152cb750ee2c185530f4e4b1d69b40c28` | `f7feed43d9bc8a023fba23291a0cab76dcb1e3e9` | docs(stage-7): human checks for Stage 7 |
| 2026-11-17 | `023ec47b57cd5e501e46bd1abe12b12fae47d87c` | `53fd76b21237c8eb3fab2b2220e8b029793c51a0` | fix(compute): refuse an over-size checkpoint before streaming it |
| 2026-11-17 | `07e470f098513652b67da76154d37508d36cc1a2` | `916f6a74711eaac7ee1c0ac8a0404c334820a228` | eval(stage-7): E8 reported; E9 not measured (no person has used the system yet) |
| 2026-11-17 | `0a4aa98b2db55354ed9e479b3b300ef44b463a12` | `d01612a0f4ac9e7880cc93dd656d2c6e864b09c3` | docs(stage-7): Slice 3 done on Modal; CC4 full runs started |
| 2026-11-17 | `110997b83555cf903d86ebcd0722e1dd924237ee` | `d9ed653ca420dc6dad15a0f12b8e68de247b1ff1` | fix(compute): a creation in flight is never orphaned, has a deadline, and is reconciled under the kill switch |
| 2026-11-17 | `1195c6777206b0908a2fd7ad922531595773b132` | `862da9f9a375286d6f8639375b7fef8742a7f5e1` | docs(stage-7): v1.11 addendum on the fixes as built, audit outcomes, item 2-5 status |
| 2026-11-17 | `136eb2081b8eaa4abbb83f8001f577153035206c` | `fe2be95c8c5a7720bced0b76b58d3d159877b99a` | docs(stage-7): E1/E2/E7 results in STATUS; E3/E4 Study driver |
| 2026-11-17 | `172fe8f2ec32dc264fc9e4bde114cf45197d981d` | `8152c4aa016559017cdf3189fb18ac8ae9603db6` | feat(deploy): production compose, Caddy edge, GHCR images, make deploy, backups and restore drill (Stage 7 Slice 2) |
| 2026-11-17 | `1ad3490c4c61aacc5d53824921e5a4646e7e28e0` | `0ba110c087be6884cad3c08f2f39366584660d12` | eval(stage-7): E1/E2/E7 on the 29 v1.10 SynthPapers (replayed, no spend) |
| 2026-11-17 | `1fc0665358e5c3d84f2c5b3aedcfbb8326f20f14` | `66c5a8411de98ddba11122350e6c823b2b5792f0` | fix(compute): a run given up while Modal is unreachable is charged its worst case too |
| 2026-11-17 | `238e64fda83c6a5b35bacd8e532c56731ef05b1e` | `a73d2d57a0cfae6d33407d36bfa8408747ed3c93` | feat(web): public evaluation dashboard from the committed results (Stage 7 Slice 6) |
| 2026-11-17 | `345788cc3cc285378a722aa652704b553c45b4b9` | `4df79278a2d21f85eb50ea713402a8c0c8a31dae` | docs(stage-7): four real papers proposed with draft ledgers for your check (D-S7-2 is 4-5, not 10) |
| 2026-11-17 | `37bc3f29ac59556bdba9e6cd9622920a34ecdb99` | `a918b90fe2a666d4cecc8344cb24361393782f73` | eval(stage-7): E5 tooling for the SynthPaper part (v1.10 item 7) |
| 2026-11-17 | `39ae1b025ab0bc7e46dd9390424fa36247ab25ff` | `1b06b346bdf758e213731d3b19ecec2464028620` | docs: README describes the system as built (Stage 7) |
| 2026-11-17 | `41305dfb6ce345386927556a04d60c9bcea755ca` | `ed07115f5034643522f2466e556dc18aa457f85f` | fix(compare): a deviation is reported as a deviation, not as text added from the paper |
| 2026-11-17 | `4489e97964cf52ba23233dc5422fa091855b315c` | `912a36997c8c06b7b60e7be58ec0b36976451f6a` | feat(scripts): modal_dod can resume an existing DoD Study, with a spend ceiling and a named approver |
| 2026-11-17 | `5080fdee82188e0301f5023e488f04cb1809b30d` | `92f4c59efc671e5753e339fcc9632e9f80753e81` | feat(dod): --clean CC4 re-run (D-S7-4 a): no hand additions, one ASSUMED deviation |
| 2026-11-17 | `5524898a2e757a3f0ab43bc903777792287843ef` | `c6e491080b8c38c1afae3222467526dd125d03a5` | Merge fix/cc4-create-wait: slow Modal creates no longer hide running sandboxes (CC4), with the security review's fixes |
| 2026-11-17 | `56cd25df170aeb2a99af8277c6138a90a27ee9d4` | `d8803655882d92760428880a86421192d97a2e7f` | feat(llm): journal each batch id at submit; --resume reads a paid batch's results |
| 2026-11-17 | `59f0f2e4b43e00fa43bf1828e1e2c4142119fcd0` | `03e92e2ba34ed92bb6e4a21625d478df7d8fbd0a` | test: the spend-cap test knows the caps you raised; the live e2e no longer runs the offline-demo spec |
| 2026-11-17 | `5a5fae2752f08f68e262c90e493bfafea4ecc392` | `140c3d67e3f2647491fd0cd26621192e6ded1b51` | eval(stage-7): E3/E4 on the v1.10 subset (local Docker, no spend) |
| 2026-11-17 | `5b6fdacd11ef8eba53437973d0ac29c97651ba88` | `079c6738ade3cdf019cd917f8503e6ef78b2ca44` | docs(blueprint): demo script §23.1 steps 7-8 say what the results show |
| 2026-11-17 | `5d9b1ff04b6ccecfc39e97e1c0fe1109e6fa53fb` | `c2d270ea1fe45c634d2f2d598580c02b7a99e533` | feat(llm): Message Batches support for evaluation calls (Stage 7) |
| 2026-11-17 | `6602396e6c028dbace991de120926b19bd2b8c9e` | `145ddce8509be8173fb0f0c0d78bc2f7d7a3d84e` | feat(lab): exploratory Lab runs from the inferred unknowns (Stage 7, F22, backend) |
| 2026-11-17 | `6e4c385a13185e6d004a1ac7d9d7fd6ced05fa60` | `663d9fa1d7a75fb5a032acd15a24b30f6c0e1629` | fix(web): live charts drop a lost segment's points after a resume (Stage 6 known issue) |
| 2026-11-17 | `71e03d32c83b01c7c563f81fe0d334aa6da567fb` | `d444c93aa62f620b94dc5dfe4a8913877bf6b718` | eval(stage-7): E2 post-hoc re-measure under v1.11, reported beside v1.10 |
| 2026-11-17 | `78c0797349d39e0ffe55279d1ccb6517bbe82cb2` | `2d098f958b21d31557e627369afe506b253a6ebe` | docs(stage-7): status after E3/E4, CC4 in flight, Slices 3, 6 and 8 |
| 2026-11-17 | `7e9e94128ae128062be301455972618f5ba4006d` | `8d06a73281412fa44e3762bcb618ff1299b02cd4` | fix(compute): hostile-checkpoint tests (L-7) and a per-run checkpoint copy interval (L-2) |
| 2026-11-17 | `83bd9ee0817a3a1af3dfbe5bd9ad72d5c4a643ce` | `4cfb463571704cd1a3ba9d1654db3827ba94a484` | eval(stage-7): 10 Coder recordings for the E3/E4 subset; E5 LLM-guess baseline |
| 2026-11-17 | `84536d0ab1e3138a2d11e53830de9487928b6102` | `597d2349975e4e8d65ea272bcbed3fc54bb1e45d` | test(web): Playwright on Chromium and WebKit at phone and tablet sizes (Stage 7) |
| 2026-11-17 | `8a9d38eb7ff2826d024de3d46dd4614df66abb64` | `e0bfd5ae9bcb6611b1cb79ad9c86981a0f5e4d59` | docs(stage-7): state only the verified cause of the E2 table misses |
| 2026-11-17 | `8b72bf14469f6b254547f09dcfe55331e7ca7d69` | `538b310d01813a214807898f70258c7f6468003b` | eval(stage-7): generate the v1.10 SynthPaper batch (29 papers, before any extraction) |
| 2026-11-17 | `91552685ed357f53b02c0c3650645c208aedfec8` | `f51ce8157b1ae5c8bf9771c2d2b3ab1796e4b9a6` | docs(eval): EVALUATION_PLAN v1.11, written before the E2 fixes and their post-hoc re-measure |
| 2026-11-17 | `94db878dfc51e074d02cf685d851a80fba342172` | `b01f67a398cd5ae83cef6581f791e2a982a4f9b0` | eval(stage-7): clean CC4 Coder recording (D-S7-4 a), recorded on local Docker |
| 2026-11-17 | `9985b83280c272ec4c332354548866f23bada13a` | `f0f2c2bf4b64f3c344aa5536474282c660590832` | docs(eval): EVALUATION_PLAN v1.10, SynthPaper evaluation pre-registered before generation |
| 2026-11-17 | `9a3ef91f002ee1dbe657f1d4db9e731d6af03c58` | `63b644e8f7d6a5207ec5df1bd243325c85dbf364` | feat: show a repository's README disclaimer with the code and the result (Stage 6 known issue) |
| 2026-11-17 | `a66a4375874dfc83384a440d5d7662dd1f178e63` | `628732562b848ec9ae679760a29cf8d30ecda521` | fix(web): the Lab shows on a classified Study, says what the current revision runs, and replay no longer floods /execution |
| 2026-11-17 | `aded752e24abf0d5fd38c372ada31a24014c4dfc` | `1825842fe1126a5ac2cbcff030a1a90a66505c67` | fix(execution): a plan that runs nothing cannot be approved; a stuck one ends |
| 2026-11-17 | `becf60581f4203fea1bc4a23775dc93bc1c2a720` | `f140dead3bda43c4f86870fd36e22dd44f950c5a` | docs(stage-7): status at usage limit; SynthPaper scorer (not yet run) |
| 2026-11-17 | `cff469bb01310cabad78566791f67ed383e90d0c` | `072b66cf636acc90c307a56a2d054a56653c0906` | fix(compute): a sandbox stopped while being created is charged to the Study |
| 2026-11-17 | `d9acee29275c51cc12d290cc5fb47c28f5ff1554` | `d30a99ce083e87e2fec121b19e64b8832a4717c7` | chore(eval): Modal spend lines of CC4 attempt 2's pilots (cut off by a network loss) |
| 2026-11-17 | `e1ac83c2373187d0212001a5cb10acab8ae816ed` | `384115d3c1bf1f914a2a6a8b45f557717bde577d` | fix(compute): a slow Modal create no longer hides a running sandbox, and is never labelled a timeout (CC4) |
| 2026-11-17 | `e33e0caaddef9896cd9aaf1ad14a363aac36b487` | `1b31357ab4218820e55b1c816b7df68a53b08f00` | docs(stage-7): CC4 clean re-run outcome and the decision it needs |
| 2026-11-17 | `e364fe6b8dd75115264bb1c23d3d627d3ff58b1d` | `0b2d49c2dacf705ab44f386756e3c4d7e04752e8` | feat(understanding): record a known deviation from the paper as ASSUMED (Stage 7) |
| 2026-11-17 | `ebade3da3605a2fb33ca0e7c6676344bd0781b42` | `7ca77b06be1cafda687069ef85ea7089dca13b2e` | fix(ingest): log axes with wide labels, and table values quoted by their caption (EVALUATION_PLAN v1.11) |
| 2026-11-17 | `ebd3dc9896f1620624a93446d3dfe1e0fd86c350` | `2992fcb0ffcd2c6de8e32ce156837468f5feb210` | eval(stage-7): 29 SynthPaper extraction recordings from one Message Batch ($0.6491) |
| 2026-11-17 | `f0f014fee8bf3184ad963776d2653311e625458e` | `111bd99c1abbb3e2a63d566c2860b8e3eea07c45` | fix(spec): a table row is never taken for another quantity, or when two rows qualify |
| 2026-11-17 | `f3a9a39609818cd9ff19692e27cb634e3fcabd35` | `dac8a2ee37e7c3c34a083bacee1a46d888720f6e` | eval(stage-7): E5 result for s7_mlp_01 (1 of 4 cases) |
| 2026-11-17 | `f5121a0a1ef00039b5b7879ce71e40c3a64a906e` | `b903f063f8d32b8ece3f3091a022a10ae751919b` | feat(demo): offline demo build and no-spend mode (Stage 7 Slice 4) |
| 2026-11-17 | `f513dad17f73dd62c3183a55b56c3c53ea46247c` | `765661a190c90343ab42639ed202ce4f86153920` | docs(stage-7): Slice 4 done; CC4 frozen report note |
| 2026-11-17 | `f61f9c60d82088e313bf07830d54d055fb89c607` | `c47031e703154765ff3f51d5a47cdc70fc2b6976` | docs(stage-7): Slice 2 done locally (make check green); what needs Hassan |
| 2026-11-17 | `faf47835075a1161950e499728e20abdc4968d18` | `40e4875a7003e8d71be1b35280327e0fb374428c` | feat(web): the Lab panel (Stage 7, F22) |
| 2026-11-18 | `11135adad33eb590492a20d763fdb590604e7657` | `d7d6fd500903bec9550626ac91beea90ad434758` | eval(stage-7): E5 result for s7_mlp_02 (2 of 4): decided misspecified |
| 2026-11-18 | `1475b314aaabcaed5d87cfa361e1c106cc9c4a3b` | `d523c959270f9d5e430ae44058bb44f4b653ceda` | eval(stage-7): E5 result for s7_sir_01 (3 of 4): engine_failed, the revision has no experiment to simulate |
| 2026-11-18 | `1c875fb1a35bbe54f2d342f38c1492a593e27013` | `3b6f26ad598ace1d0f0be452b9671a3772da84a8` | fix(deploy): RDX_ACME_EMAIL reaches Caddy; RUNBOOK installs docker-ce, drills without make, backs up at 21:30 UTC |
| 2026-11-18 | `210faebc9811d04e5dabb128b63a271b44b1ab64` | `5c6df5d06356b7d42d9aa630b94197e72757d802` | fix(compute): the kill switch and demo mode also hold parsing, code generation and inference engine runs (security audit M1) |
| 2026-11-18 | `2550a3f9dff059d07bb425205ebfeb7ebf65f5d7` | `c5fb92098ee44a60a7a45ea36543a85065217f58` | fix(ci): the Stage 7 SynthPaper PDFs are test fixtures, so they stay out of LFS |
| 2026-11-18 | `26620756b56706af8fcce451e9c6b4f23f37274d` | `09b9ff8b080b9882889b70cc917cc92bc18f76a5` | eval(stage-7): post-hoc E5 (v1.12) s7_sir_01: both rates inferred, decision rejected |
| 2026-11-18 | `292c18bba6058aa57b29e3deac135e2b13995a8c` | `1c5cc467ef4e0855948925cd4efbc2e9bcb8e0d9` | docs(stage-7): CC4 attempt 2 result (INCONCLUSIVE; within scope APPROXIMATE) and the post-hoc E5 in STATUS |
| 2026-11-18 | `2c25bab3c259bdb194d0d75d561f43ac9b3241d3` | `69286cbfbbd69d966a57c6b581434eb06b8d7164` | test(codegen): re-record the CC2 and CC5-structural Coder conversations after the v1.11 table fix |
| 2026-11-18 | `49fbaec3c0934991ac67c996e843ed5e2704f2d8` | `e3646e83ae487a98bee0999dfc132d284f8faa8d` | fix(compute): the daily compute quota is a per-owner ceiling, claimed under a lock, engine runs included (security audit M2) |
| 2026-11-18 | `5956924d7e9792a5ba75ce02f5a2743556b0a9ea` | `1e87f9565983f9c77146cf54b77a753a0c0438a3` | docs(stage-7): STATUS for the deployment fixes, image tag, CI fix, E5 SIR fix and v1.12 |
| 2026-11-18 | `7e42bd9c7ca56c0bac62667d55ecdb588f3cca4f` | `a3d6d1da72cbcfc46a638631e52aa00faf8c5aa3` | fix(api): a deployed WebSocket accepts its own origin (security audit L1) |
| 2026-11-18 | `8f2fcdf7c9ef24155659d594b71eeea9a99a4dbe` | `bc76b7d87c402c3dcfebf31d73b5c33edf665fc2` | docs(stage-7): STATUS: M2 fixed |
| 2026-11-18 | `93403a2dcd8b195330460a1a02376e9db794eeda` | `9701af04c14cacd2f937977e0a9d6207f1332af4` | docs(eval): EVALUATION_PLAN v1.12, written before the post-hoc E5 SIR re-run |
| 2026-11-18 | `965b443126cf81e07448e7f4bc178ed66f54eea9` | `f1a452230c97ed572787504601aaf4f96deed5a3` | fix(inference): a Study blocked only by the values being inferred can still be inferred |
| 2026-11-18 | `a1c7ee12c4b1f9f0a897c930323021dec9fa2136` | `a1c5e2afd991a8beb4a823d9c71bd39c6928fc5d` | eval(stage-7): E5 SynthPaper part scored: 2/2 MLP intervals cover, both beat the baselines; SIR unknowns not measured |
| 2026-11-18 | `bebf8d74ddb77a4c500d2af5932687e309ba2f6e` | `1b5f6af1b1f55b62be65eb76710295d3a399f6ab` | ci(images): build any commit by pushing an images-* tag to it |
| 2026-11-18 | `e8188c5bef94eb1a84d405893ed89160c004990e` | `47b0bfc223fca552c3656b2cf244b18a3f5b8c60` | fix(scripts): modal_dod approves again only after a run has moved |
| 2026-11-18 | `e96038261bbe4b56f1f0e10e7b3f134211fc5965` | `74a0d1fef8f2ae60b7c5c8f1edaa80acaac38e89` | docs(stage-7): CC4 attempt 2 state after the restart, the re-evaluated gate and the quota wait |
| 2026-11-18 | `ecbeb46746b61612ae08114db2d0384de18928de` | `e6ff5398232a4b18913860bdb83d0447a062c2fc` | eval(stage-7): post-hoc E5 (v1.12): 6/6 hidden values inside the 90% interval; scorer path bug fixed and disclosed |
| 2026-11-18 | `fb0cef09fea85210c0bb4d19af46271e5926ce1d` | `07c5bc5d46dee3401e6ecb93aeb55ecc1036a1be` | eval(stage-7): post-hoc E5 tooling never overwrites the v1.10 result of record |
| 2026-11-18 | `fc18c8d251a1155587b0f6a5ef57c87100781bce` | `3f85b4f75929582e74f83d84108df45330f1514b` | docs(stage-7): STATUS: paused here, open security items, next steps |
| 2026-11-19 | `12e9774a2469e5586ade57a77076ece56c742e45` | `be30fc7f79bed4127bd33e9a2403e1ae47fc2ea2` | fix(deploy): each production container gets only the secrets it uses (security audit L2) |
| 2026-11-19 | `145fc69db3c35d9c3b5703e676acf0d01704ed7c` | `0318ec5f1b5a203714d079cc0d3705d1d4b768f5` | docs(stage-7): science re-audit round 2 (PASS): correct the lost spend line's timeline, E6 of record first, class-table detail |
| 2026-11-19 | `157a9e265738336d406bde3b941399119d4e8624` | `92723d98cc054d898b84e94bf7afede450987b0f` | docs(stage-7): security re-audit of M3 and the spend-log guard (M3-b, S-1 fixed; LOWs open) in the report and STATUS |
| 2026-11-19 | `16a1d716e2f34da1fb41f95dbe08fbded42f9d5b` | `8147c63d4bb37240c3bc091faa2af0578b86f8fb` | fix(deploy): actions pinned to commit SHAs; the VM refuses images whose digest differs from the Release images run (security audit L5) |
| 2026-11-19 | `3ac21ff8d5ea8b7834ecb27a73c37df0df10278f` | `cd34e3556204aaa5123c9343b1d452089f0a428a` | fix(compute): a Modal sandbox whose spend-log start line was lost still counts towards the stage cap |
| 2026-11-19 | `500fda3ad929f4ff9ba090b12d354a0ec024dd00` | `3a21e695b84112209cc7ff16e2bb64f58792373b` | docs(runbook): after the first deploy: invite, admin, backup and restore drill on the VM |
| 2026-11-19 | `51a75bc33c9e2ddd13d92a1f68141674cf284590` | `da77ad028945d49e9d35e978956896f3b6f084a6` | docs(stage-7): STATUS: spend log out of git, S-2/S-3 |
| 2026-11-19 | `5d78aae4f6c15f991c7a6c1a5708cb1337b2c51d` | `2c3ac2ce60553aaf21d18b73a96564ba9b5611c7` | fix(inference,compute): inference never simulates a denied plan; the create reaper restores a lost spend line (security re-audit M3-b, S-1) |
| 2026-11-19 | `5f365ef4169d58d9653c3dbc7b8652e680ed8175` | `f4d76298e05d88d7d67cb9ae842b3dd62930afb8` | fix(edge): Caddy's access log holds no share or CSRF token; explain the explicit X-Forwarded-For override (security audit L4) |
| 2026-11-19 | `65cf99dbe854931f86c3ef01cfc981fe24431a7d` | `99b15eada258c0b353a338108a842b24f2b35560` | docs(stage-7): STATUS and report point to the green images tag of 92723d9 |
| 2026-11-19 | `696bc08bcb116df6d4fc8eac7d4385506328d975` | `c440c1a892b67d38836e180275e6ca53c8c672a7` | fix(backup): cron backups find RDX_TAG and the host-only SAS URL, archive worker-state; no secret on a command line (security audit L3, L6) |
| 2026-11-19 | `7a80d2d114ce8c39124848e11b24d0f0667fe33a` | `8526c594ff48337430e180c1e4d88ebdee9255ec` | fix(web): the offline demo bundle (real papers) never reaches the web image (security audit L7) |
| 2026-11-19 | `bac77598dad5fc4ed1a84408c51a8b30728e0862` | `352b5a3016b9aa53f7f3b2e4918169ccede01ebf` | fix(inference): re-planned inference experiments are previewed, priced by hardware and need their cost approved (security audit M3) |
| 2026-11-19 | `cc6750de7ede5c9e5b5030c703fff460b3cdbd1f` | `d31f300e866c3eba133a8459e658bacb6900fe0a` | fix(eval): make e5-infer never overwrites a written result, with or without out= (security audit L8) |
| 2026-11-19 | `daa877ab4d6c3bf6d9a1328d66f2f758721ceb06` | `3e42ac4049005f425034d9f5b22044dd5f03d442` | fix(deploy): a failed smoke test always ends in "DEPLOY FAILED at: smoke"; wait up to 2 min for the first certificate |
| 2026-11-19 | `e21ea5f75fa4b49563c8d439848d1f5b2a74316f` | `2449f98f2fefe9902995d9f23fa70235cac19f6a` | docs(runbook,stage-7): after the first deploy with backup.env; STATUS: L9, re-audit LOWs, auditors and report after 23 Nov |
| 2026-11-19 | `e8825f4cbf224372815014cc1c89b9f887f0af7c` | `4ab0fd92f787b49228f84b54fc43586925d6f7e2` | docs(stage-7): STATUS: deploy smoke fix |
| 2026-11-19 | `fbb4a54aee1b52fc4c1f546996945270a4136a14` | `f4f2fcfd4f1a01f06177d771cae21417e576772a` | docs(stage-7): report draft, science-audit fixes to the report and the evaluation dashboard, STATUS |
| 2026-11-19 | `ff9e8e5c31657644459a4176c5b2e511ee3a188d` | `af5339619200b619ca26740985704bcf8df5da6b` | fix(compute): the live Modal spend log is a git-ignored runtime file; parser and engine sandboxes restore a lost start line (security re-audit S-2, S-3) |
| 2026-11-21 | `43bc9d21f5993a4eb7006474108d6556f5ff41d3` | `0d50119200048654036147cce90234af6e449f71` | Stage 7: deployment, hardening, evaluation, demo readiness (#11) |
| 2026-11-21 | `749235b09d27247541052a1c44c117791cf07e0d` | `afd1ed6a00277d61100a8949c0aca4878a723fec` | docs: Stage 7 merged (PR #11); release tag and deploy command (#12) |
| 2026-12-06 | `6ee10fb5a5da848dab5f17a1c66960577d47408d` | `0c9f75a41143a3f63127c590ca99fbf13a99da8b` | fix(ingest): a list value matches the same numbers printed as one list |
| 2026-12-06 | `b2414643697b5b35296057419525b09f8eba3706` | `1c564394d97ed47119ac2102f60594db708e4468` | fix(deploy): region check, worker state ownership, production paths outside the image |
| 2026-12-06 | `bb90e87109937b8b619dc1cb000e6ea91138e776` | `45e0e1d5c397d8e2e4126d0bd41120b98510e4f0` | docs(ui): audit and plan for the product UI overhaul |
| 2026-12-07 | `1d1d2f13386def2456e1e3b579d08351a7efe0e1` | `5a34e96e2646ab33a44337334ef9e1524b8b00f4` | Product UI overhaul: plain language, study tabs, Code tab, Google sign-in (#13) |
| 2026-12-07 | `33db3338d2cac84fcc1f5155f63c01a7079ecb31` | `6caa6cf89c6400a6bd421790e836605922ee31b3` | UI round 2: delete studies, dark theme, account menu and invites, live-site fixes (#15) |
| 2026-12-07 | `401abac809849920713dc8cf5dae8d156c4713da` | `d8b413859ae162c9bcf75ee50c996636f9d25d9e` | docs: product UI overhaul merged (#14) |
| 2026-12-08 | `b3ebeb66672e69fd1bfcfa16ff5eae4e6d9e955e` | `9fbf970e0223c848c7b3709e75d5c3450c67c047` | docs: UI round 2 merged (#16) |
| 2026-12-12 | `1da71ff186735f3a46aa5191d6b9d60dcca009b2` | `e3fef9c1d22e413ba4d127faeff40802a7b3976e` | docs: flagship UI redesign merged (#17) (#18) |
| 2026-12-12 | `f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb` | `a8474281f265357c6a785f58de9502e67fc7be48` | feat(ui): flagship frontend redesign (#17) |
