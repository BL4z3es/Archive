-- Seed predicates (T-004). functional = one current value per subject: a new
-- value supersedes the old one (ADR-0003). Everything else is multi-valued.
-- The extractor may add predicates later; new ones default to non-functional
-- until consolidation decides.
--
--   functional:     lives_in, works_at, job_title, born_on, born_in, birthday,
--                   nationality, native_language, spouse_of, primary_email,
--                   primary_phone, current_project, timezone, preferred_name,
--                   uses_laptop, uses_os, status_of, deadline_of, located_in, age
--   multi-valued:   leads, likes, dislikes, prefers, knows, friend_of, family_of,
--                   member_of, works_on, speaks, owns, uses, visited,
--                   interested_in, skilled_in, studies, part_of, related_to,
--                   co_leads, competes_in, attended

INSERT INTO predicates (name, functional, description) VALUES
  ('lives_in',        true,  'current city or place of residence'),
  ('works_at',        true,  'current employer or organisation'),
  ('job_title',       true,  'current role or title'),
  ('born_on',         true,  'date of birth'),
  ('born_in',         true,  'place of birth'),
  ('birthday',        true,  'birthday (day and month)'),
  ('nationality',     true,  'nationality'),
  ('native_language', true,  'first language'),
  ('spouse_of',       true,  'current spouse or partner'),
  ('primary_email',   true,  'main email address'),
  ('primary_phone',   true,  'main phone number'),
  ('current_project', true,  'the main project right now'),
  ('timezone',        true,  'IANA time zone the subject lives in'),
  ('preferred_name',  true,  'how the subject wants to be addressed'),
  ('uses_laptop',     true,  'current primary laptop'),
  ('uses_os',         true,  'current primary operating system'),
  ('status_of',       true,  'current status of a project or thing'),
  ('deadline_of',     true,  'current deadline of a project or event'),
  ('located_in',      true,  'where a place, org or thing is'),
  ('leads',           false, 'groups or projects the subject leads'),
  ('age',             true,  'age in years'),
  ('likes',           false, 'things the subject likes'),
  ('dislikes',        false, 'things the subject dislikes'),
  ('prefers',         false, 'preferences, one fact per preference'),
  ('knows',           false, 'people the subject knows'),
  ('friend_of',       false, 'friendship'),
  ('family_of',       false, 'family relation'),
  ('member_of',       false, 'membership in a group, club or team'),
  ('works_on',        false, 'projects the subject works on'),
  ('speaks',          false, 'languages spoken'),
  ('owns',            false, 'things owned'),
  ('uses',            false, 'tools or products used'),
  ('visited',         false, 'places visited'),
  ('interested_in',   false, 'topics of interest'),
  ('skilled_in',      false, 'skills'),
  ('studies',         false, 'subjects or schools studied at'),
  ('part_of',         false, 'part-whole relation'),
  ('related_to',      false, 'generic relation'),
  ('co_leads',        false, 'shared leadership of a group or project'),
  ('competes_in',     false, 'competitions entered'),
  ('attended',        false, 'events attended')
ON CONFLICT (name) DO NOTHING;
