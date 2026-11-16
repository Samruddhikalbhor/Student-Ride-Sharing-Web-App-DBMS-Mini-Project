-- For your EXISTING local database (the tables already exist).
-- Run the statements one at a time in MySQL Workbench / the mysql prompt.
USE ride_sharing;

-- 1) Look for duplicate seats created by the old double-accept bug.
SELECT ride_id, student_id, COUNT(*) AS copies
FROM Ride_Participation GROUP BY ride_id, student_id HAVING COUNT(*) > 1;

-- 2) If step 1 returned rows, keep only the oldest row of each pair.
DELETE rp1 FROM Ride_Participation rp1
JOIN Ride_Participation rp2
  ON rp1.ride_id = rp2.ride_id AND rp1.student_id = rp2.student_id
 AND rp1.participation_id > rp2.participation_id;

-- 3) One participation row per student per ride (the new code relies on this).
ALTER TABLE Ride_Participation ADD UNIQUE KEY uq_ride_student (ride_id, student_id);

-- 4) Faster pending-request lookups.
CREATE INDEX idx_request_ride_status ON Ride_Request (matched_ride_id, status);

-- 5) OPTIONAL, run ONCE, only if you want to keep old rides.
--    The old code subtracted a seat from seats_offered on every accept; the new
--    code treats seats_offered as total capacity, so add those seats back.
--    (For demo/test data it is simpler to delete the old rides and recreate them.)
-- UPDATE rides r
-- SET r.seats_offered = r.seats_offered +
--     (SELECT COUNT(*) FROM Ride_Participation rp
--      WHERE rp.ride_id = r.ride_id AND rp.role = 'passenger' AND rp.status = 'confirmed');
