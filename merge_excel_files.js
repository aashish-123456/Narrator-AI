import React, { useState, useRef } from 'react';
import { Upload, CheckCircle, AlertCircle, Users, FileText, Database, Download, ChevronDown, ChevronRight, Activity, Pill, Shield, Syringe, Heart, Calendar, FileBarChart } from 'lucide-react';
import * as XLSX from 'xlsx';

// Utility function to parse CSV
const parseCSV = (text) => {
  const lines = text.trim().split('\n');
  if (lines.length === 0) return { headers: [], rows: [] };
  
  const headers = lines[0].split(',').map(h => h.trim());
  const rows = lines.slice(1).map(line => {
    const values = line.split(',').map(v => v.trim());
    const row = {};
    headers.forEach((header, idx) => {
      row[header] = values[idx] || '';
    });
    return row;
  });
  
  return { headers, rows };
};

const parseUploadedContent = (file) => {
  if (file.kind === 'excel') {
    const workbook = XLSX.read(file.content, { type: 'array' });
    const firstSheetName = workbook.SheetNames[0];
    const sheet = workbook.Sheets[firstSheetName];
    const rows = XLSX.utils.sheet_to_json(sheet, { defval: '' });
    const headers = rows.length > 0
      ? Array.from(rows.reduce((set, row) => {
          Object.keys(row).forEach((key) => set.add(key));
          return set;
        }, new Set()))
      : [];
    return { headers, rows };
  }

  return parseCSV(file.content);
};

// Find common columns between two header arrays
const findCommonColumns = (headers1, headers2) => {
  return headers1.filter(h => headers2.includes(h));
};

// Validate schema for each file type with flexible matching
const validateSchema = (fileName, headers, allFiles) => {
  const lowerFileName = fileName.toLowerCase();
  
  if (lowerFileName.includes('patient')) {
    // For patient files, check for standard Id or any identifier column
    return headers.includes('Id') || headers.includes('ID') || 
           headers.includes('PatientId') || headers.includes('PATIENT_ID') ||
           headers.some(h => h.toLowerCase().includes('patient') && h.toLowerCase().includes('id'));
  } else {
    // For other files, check for PATIENT column or find common columns with patient file
    if (headers.includes('PATIENT') || headers.includes('PATIENT_ID') || headers.includes('PatientId')) {
      return true;
    }
    
    // If standard column not found, look for common columns with patient file
    const patientFile = allFiles.find(f => f.name.toLowerCase().includes('patient'));
    if (patientFile) {
      const patientHeaders = parseUploadedContent(patientFile).headers;
      const commonCols = findCommonColumns(headers, patientHeaders);
      return commonCols.length > 0;
    }
    
    return false;
  }
};

// Patient-centric merge logic with flexible column matching
const mergePatientData = (files) => {
  console.log('=== START MERGE ===');
  console.log('Files received:', files.length);
  files.forEach(f => console.log('  -', f.name, '- size:', f.size));
  
  const patientsFile = files.find(f => f.name.toLowerCase().includes('patient'));
  if (!patientsFile) {
    console.error('ERROR: No patients file found!');
    return { error: 'No patients file found' };
  }
  
  console.log('Patient file found:', patientsFile.name);
  
  const patientData = parseUploadedContent(patientsFile);
  console.log('Patient data parsed - Headers:', patientData.headers);
  console.log('Patient data parsed - Rows:', patientData.rows.length);
  
  const patients = {};
  
  // Find the patient identifier column
  const patientIdColumn = patientData.headers.find(h => 
    h === 'Id' || h === 'ID' || h === 'PatientId' || h === 'PATIENT_ID' ||
    (h.toLowerCase().includes('patient') && h.toLowerCase().includes('id'))
  ) || patientData.headers[0]; // Fallback to first column
  
  console.log('Patient ID column identified:', patientIdColumn);
  
  // Initialize patient records
  patientData.rows.forEach(patient => {
    const patientId = patient[patientIdColumn];
    console.log('Initializing patient:', patientId);
    patients[patientId] = {
      ...patient,
      _patientIdColumn: patientIdColumn,
      claims: [],
      medications: [],
      encounters: [],
      procedures: [],
      allergies: [],
      immunizations: [],
      devices: [],
      carePlans: [],
      conditions: [],
      observations: []
    };
  });
  
  console.log('Total patients initialized:', Object.keys(patients).length);
  
  // Merge other domain files
  files.forEach(file => {
    if (file.name.toLowerCase().includes('patient')) {
      console.log('Skipping patient file:', file.name);
      return;
    }
    
    console.log('Processing domain file:', file.name);
    const data = parseUploadedContent(file);
    console.log('  Headers:', data.headers);
    console.log('  Rows:', data.rows.length);
    
    const domainType = getDomainType(file.name);
    console.log('  Domain type:', domainType);
    
    // Find the linking column - try standard columns first
    let linkColumn = data.headers.find(h => 
      h === 'PATIENT' || h === 'PATIENT_ID' || h === 'PatientId' || h === 'Id'
    );
    
    // If no standard column found, find common column with patient file
    if (!linkColumn) {
      const commonCols = findCommonColumns(data.headers, patientData.headers);
      console.log('  Common columns:', commonCols);
      if (commonCols.length > 0) {
        // Prefer columns with 'id' or 'patient' in the name
        linkColumn = commonCols.find(c => 
          c.toLowerCase().includes('id') || c.toLowerCase().includes('patient')
        ) || commonCols[0];
      }
    }
    
    if (!linkColumn) {
      console.warn(`  WARNING: No linking column found for ${file.name}`);
      return;
    }
    
    console.log('  Link column:', linkColumn);
    
    // Merge records
    let mergedCount = 0;
    data.rows.forEach(row => {
      const patientId = row[linkColumn];
      if (patients[patientId]) {
        patients[patientId][domainType].push({
          ...row,
          _linkedVia: linkColumn // Track which column was used for linking
        });
        mergedCount++;
      } else {
        console.log('  Patient not found for ID:', patientId);
      }
    });
    console.log('  Records merged:', mergedCount);
  });
  
  const result = { 
    patients: Object.values(patients),
    linkingInfo: {
      patientIdColumn,
      totalPatients: Object.values(patients).length
    }
  };
  
  console.log('=== MERGE COMPLETE ===');
  console.log('Total patients in result:', result.patients.length);
  console.log('Sample patient:', result.patients[0]);
  
  return result;
};

// Determine domain type from filename
const getDomainType = (fileName) => {
  const name = fileName.toLowerCase();
  if (name.includes('claim')) return 'claims';
  if (name.includes('medication')) return 'medications';
  if (name.includes('encounter')) return 'encounters';
  if (name.includes('procedure')) return 'procedures';
  if (name.includes('allerg')) return 'allergies';
  if (name.includes('immunization')) return 'immunizations';
  if (name.includes('device')) return 'devices';
  if (name.includes('care')) return 'carePlans';
  if (name.includes('condition')) return 'conditions';
  if (name.includes('observation')) return 'observations';
  return 'other';
};

// Get icon for domain type
const getDomainIcon = (type) => {
  const icons = {
    claims: FileBarChart,
    medications: Pill,
    encounters: Activity,
    procedures: Heart,
    allergies: Shield,
    immunizations: Syringe,
    devices: Activity,
    carePlans: Calendar,
    conditions: AlertCircle,
    observations: Activity
  };
  return icons[type] || FileText;
};

const HealthcareDataIntegration = () => {
  const [files, setFiles] = useState([]);
  const [uploadedFiles, setUploadedFiles] = useState([]);
  const [validationResults, setValidationResults] = useState([]);
  const [mergedData, setMergedData] = useState(null);
  const [expandedPatients, setExpandedPatients] = useState(new Set());
  const [currentStep, setCurrentStep] = useState('upload'); // upload, validate, merge, dashboard
  const [isMerging, setIsMerging] = useState(false);
  const fileInputRef = useRef(null);

  const handleFileUpload = (e) => {
    const newFiles = Array.from(e.target.files);
    const filePromises = newFiles.map(file => {
      return new Promise((resolve) => {
        const reader = new FileReader();
        const lowerName = file.name.toLowerCase();
        const isExcel = lowerName.endsWith('.xlsx') || lowerName.endsWith('.xls');
        reader.onload = (event) => {
          resolve({
            name: file.name,
            content: event.target.result,
            size: file.size,
            type: file.type,
            kind: isExcel ? 'excel' : 'csv'
          });
        };
        if (isExcel) {
          reader.readAsArrayBuffer(file);
        } else {
          reader.readAsText(file);
        }
      });
    });

    Promise.all(filePromises).then(loadedFiles => {
      setUploadedFiles([...uploadedFiles, ...loadedFiles]);
      setFiles([...files, ...newFiles]);
    });
  };

  const validateFiles = () => {
    const results = uploadedFiles.map(file => {
      const { headers } = parseUploadedContent(file);
      const isValid = validateSchema(file.name, headers, uploadedFiles);
      
      // Generate helpful message
      let message = '';
      if (isValid) {
        if (file.name.toLowerCase().includes('patient')) {
          const idCol = headers.find(h => 
            h === 'Id' || h === 'ID' || h === 'PatientId' || h === 'PATIENT_ID' ||
            (h.toLowerCase().includes('patient') && h.toLowerCase().includes('id'))
          ) || headers[0];
          message = `Schema validated successfully (using '${idCol}' as patient identifier)`;
        } else {
          // Find what column will be used for linking
          const patientFile = uploadedFiles.find(f => f.name.toLowerCase().includes('patient'));
          if (patientFile) {
            const patientHeaders = parseUploadedContent(patientFile).headers;
            let linkCol = headers.find(h => 
              h === 'PATIENT' || h === 'PATIENT_ID' || h === 'PatientId' || h === 'Id'
            );
            
            if (!linkCol) {
              const commonCols = findCommonColumns(headers, patientHeaders);
              linkCol = commonCols.find(c => 
                c.toLowerCase().includes('id') || c.toLowerCase().includes('patient')
              ) || commonCols[0];
            }
            
            message = linkCol 
              ? `Schema validated successfully (linking via '${linkCol}')` 
              : 'Schema validated successfully';
          } else {
            message = 'Schema validated successfully';
          }
        }
      } else {
        const patientFile = uploadedFiles.find(f => f.name.toLowerCase().includes('patient'));
        if (file.name.toLowerCase().includes('patient')) {
          message = 'Missing patient identifier column (Id, PatientId, PATIENT_ID, etc.)';
        } else if (!patientFile) {
          message = 'Cannot validate: Patient file not uploaded yet';
        } else {
          message = 'No common columns found with patient file for linking';
        }
      }
      
      return {
        name: file.name,
        isValid,
        headers,
        message
      };
    });
    
    setValidationResults(results);
    
    // Don't auto-advance - let user click the merge button
  };

  const performMerge = () => {
    console.log('=== PERFORM MERGE CALLED ===');
    console.log('Performing merge with', uploadedFiles.length, 'files');
    console.log('Current step:', currentStep);
    console.log('Files:', uploadedFiles.map(f => f.name));
    
    setIsMerging(true);
    
    // Small delay to show loading state
    setTimeout(() => {
      try {
        console.log('Starting mergePatientData...');
        const result = mergePatientData(uploadedFiles);
        console.log('Merge result received:', result);
        
        if (result.error) {
          console.error('Merge returned error:', result.error);
          alert('Merge Error: ' + result.error);
          setIsMerging(false);
          return;
        }
        
        if (!result.patients || result.patients.length === 0) {
          console.error('No patients in merge result');
          alert('Warning: Merge completed but no patient data found. Check console for details.');
        }
        
        console.log('Setting merged data with', result.patients?.length || 0, 'patients');
        setMergedData(result);
        
        console.log('Changing step to dashboard...');
        setCurrentStep('dashboard');
        
        console.log('Resetting isMerging to false');
        setIsMerging(false);
        
        console.log('=== MERGE COMPLETE - Should now be on dashboard ===');
      } catch (error) {
        console.error('MERGE ERROR:', error);
        console.error('Error stack:', error.stack);
        alert('Error during merge: ' + error.message + '\n\nCheck console for details.');
        setIsMerging(false);
      }
    }, 300);
  };

  const togglePatient = (patientId) => {
    const newExpanded = new Set(expandedPatients);
    if (newExpanded.has(patientId)) {
      newExpanded.delete(patientId);
    } else {
      newExpanded.add(patientId);
    }
    setExpandedPatients(newExpanded);
  };

  const exportToJSON = () => {
    const dataStr = JSON.stringify(mergedData.patients, null, 2);
    const blob = new Blob([dataStr], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'patient-data-merged.json';
    link.click();
  };

  const exportToCSV = () => {
    const patients = mergedData.patients;
    const headers = ['PatientId', 'FirstName', 'LastName', 'Gender', 'BirthDate', 'Claims', 'Medications', 'Encounters', 'Procedures', 'Allergies', 'Immunizations'];
    const rows = patients.map(p => [
      p.Id,
      p.FIRST || '',
      p.LAST || '',
      p.GENDER || '',
      p.BIRTHDATE || '',
      p.claims.length,
      p.medications.length,
      p.encounters.length,
      p.procedures.length,
      p.allergies.length,
      p.immunizations.length
    ]);
    
    const csv = [headers.join(','), ...rows.map(r => r.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'patient-data-summary.csv';
    link.click();
  };

  const resetApp = () => {
    setFiles([]);
    setUploadedFiles([]);
    setValidationResults([]);
    setMergedData(null);
    setExpandedPatients(new Set());
    setCurrentStep('upload');
  };

  return (
    <div style={{ 
      minHeight: '100vh',
      background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
      fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    }}>
      {/* Header */}
      <header style={{
        background: 'rgba(255, 255, 255, 0.98)',
        borderBottom: '3px solid #667eea',
        padding: '1.5rem 2rem',
        boxShadow: '0 4px 6px rgba(0, 0, 0, 0.07)'
      }}>
        <div style={{ maxWidth: '1400px', margin: '0 auto', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
            <div style={{
              width: '48px',
              height: '48px',
              background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
              borderRadius: '12px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center'
            }}>
              <Database size={28} color="white" />
            </div>
            <div>
              <h1 style={{ 
                margin: 0, 
                fontSize: '1.75rem', 
                fontWeight: '700',
                background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent'
              }}>
                MedSync Pro
              </h1>
              <p style={{ margin: 0, fontSize: '0.875rem', color: '#64748b' }}>
                Patient-Centric Healthcare Data Integration
              </p>
            </div>
          </div>
          
          {mergedData && (
            <button
              onClick={resetApp}
              style={{
                padding: '0.625rem 1.25rem',
                background: '#f1f5f9',
                border: '2px solid #e2e8f0',
                borderRadius: '8px',
                fontSize: '0.875rem',
                fontWeight: '600',
                color: '#475569',
                cursor: 'pointer',
                transition: 'all 0.2s'
              }}
              onMouseOver={(e) => {
                e.target.style.background = '#e2e8f0';
                e.target.style.borderColor = '#cbd5e1';
              }}
              onMouseOut={(e) => {
                e.target.style.background = '#f1f5f9';
                e.target.style.borderColor = '#e2e8f0';
              }}
            >
              Start New Integration
            </button>
          )}
        </div>
      </header>

      <main style={{ maxWidth: '1400px', margin: '0 auto', padding: '2rem' }}>
        {/* Progress Steps */}
        <div style={{
          background: 'white',
          borderRadius: '16px',
          padding: '1.5rem',
          marginBottom: '2rem',
          boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', position: 'relative' }}>
            {/* Progress line */}
            <div style={{
              position: 'absolute',
              top: '20px',
              left: '5%',
              right: '5%',
              height: '3px',
              background: '#e2e8f0',
              zIndex: 0
            }}>
              <div style={{
                height: '100%',
                background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                width: currentStep === 'upload' ? '0%' : currentStep === 'validate' ? '33%' : currentStep === 'merge' ? '66%' : '100%',
                transition: 'width 0.3s ease'
              }} />
            </div>

            {['Upload Files', 'Validate Schema', 'Merge Data', 'Dashboard'].map((step, idx) => {
              const stepKeys = ['upload', 'validate', 'merge', 'dashboard'];
              const isActive = currentStep === stepKeys[idx];
              const isCompleted = stepKeys.indexOf(currentStep) > idx;
              
              return (
                <div key={step} style={{ 
                  display: 'flex', 
                  flexDirection: 'column', 
                  alignItems: 'center',
                  zIndex: 1,
                  flex: 1
                }}>
                  <div style={{
                    width: '40px',
                    height: '40px',
                    borderRadius: '50%',
                    background: isActive || isCompleted ? 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' : 'white',
                    border: `3px solid ${isActive || isCompleted ? 'transparent' : '#e2e8f0'}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontWeight: '700',
                    fontSize: '0.875rem',
                    color: isActive || isCompleted ? 'white' : '#94a3b8',
                    marginBottom: '0.5rem',
                    transition: 'all 0.3s'
                  }}>
                    {isCompleted ? <CheckCircle size={20} /> : idx + 1}
                  </div>
                  <span style={{ 
                    fontSize: '0.75rem', 
                    fontWeight: '600',
                    color: isActive ? '#667eea' : isCompleted ? '#10b981' : '#94a3b8'
                  }}>
                    {step}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Upload Section */}
        {currentStep === 'upload' && (
          <div style={{
            background: 'white',
            borderRadius: '16px',
            padding: '3rem',
            boxShadow: '0 10px 40px rgba(102, 126, 234, 0.15)',
            textAlign: 'center'
          }}>
            <Upload size={64} color="#667eea" style={{ margin: '0 auto 1.5rem' }} />
            <h2 style={{ fontSize: '1.5rem', fontWeight: '700', color: '#1e293b', marginBottom: '0.5rem' }}>
              Upload Healthcare Data Files
            </h2>
            <p style={{ color: '#64748b', marginBottom: '2rem', fontSize: '0.9375rem' }}>
              Upload CSV or Excel files for patients, claims, medications, encounters, procedures, allergies, immunizations, and more
            </p>
            
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".csv,.xlsx,.xls"
              onChange={handleFileUpload}
              style={{ display: 'none' }}
            />
            
            <button
              onClick={() => fileInputRef.current?.click()}
              style={{
                padding: '1rem 2rem',
                background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                color: 'white',
                border: 'none',
                borderRadius: '10px',
                fontSize: '1rem',
                fontWeight: '600',
                cursor: 'pointer',
                boxShadow: '0 4px 15px rgba(102, 126, 234, 0.4)',
                transition: 'all 0.3s',
                marginBottom: '2rem'
              }}
              onMouseOver={(e) => {
                e.target.style.transform = 'translateY(-2px)';
                e.target.style.boxShadow = '0 6px 20px rgba(102, 126, 234, 0.5)';
              }}
              onMouseOut={(e) => {
                e.target.style.transform = 'translateY(0)';
                e.target.style.boxShadow = '0 4px 15px rgba(102, 126, 234, 0.4)';
              }}
            >
              Select CSV/Excel Files
            </button>

            {uploadedFiles.length > 0 && (
              <div style={{ marginTop: '2rem' }}>
                <h3 style={{ fontSize: '1.125rem', fontWeight: '600', color: '#1e293b', marginBottom: '1rem' }}>
                  Uploaded Files ({uploadedFiles.length})
                </h3>
                <div style={{ display: 'grid', gap: '0.75rem' }}>
                  {uploadedFiles.map((file, idx) => (
                    <div key={idx} style={{
                      background: '#f8fafc',
                      border: '2px solid #e2e8f0',
                      borderRadius: '10px',
                      padding: '1rem',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      textAlign: 'left'
                    }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                        <FileText size={20} color="#667eea" />
                        <div>
                          <div style={{ fontWeight: '600', color: '#1e293b', fontSize: '0.875rem' }}>
                            {file.name}
                          </div>
                          <div style={{ fontSize: '0.75rem', color: '#64748b' }}>
                            {(file.size / 1024).toFixed(2)} KB
                          </div>
                        </div>
                      </div>
                      <CheckCircle size={20} color="#10b981" />
                    </div>
                  ))}
                </div>
                
                <button
                  onClick={() => {
                    validateFiles();
                    setCurrentStep('validate');
                  }}
                  style={{
                    marginTop: '1.5rem',
                    padding: '0.875rem 2rem',
                    background: 'linear-gradient(135deg, #10b981 0%, #059669 100%)',
                    color: 'white',
                    border: 'none',
                    borderRadius: '10px',
                    fontSize: '0.9375rem',
                    fontWeight: '600',
                    cursor: 'pointer',
                    transition: 'all 0.3s'
                  }}
                  onMouseOver={(e) => e.target.style.transform = 'translateY(-2px)'}
                  onMouseOut={(e) => e.target.style.transform = 'translateY(0)'}
                >
                  Validate Schemas →
                </button>
              </div>
            )}
          </div>
        )}

        {/* Validation Section */}
        {currentStep === 'validate' && (
          <div style={{
            background: 'white',
            borderRadius: '16px',
            padding: '2rem',
            boxShadow: '0 10px 40px rgba(102, 126, 234, 0.15)'
          }}>
            <h2 style={{ fontSize: '1.5rem', fontWeight: '700', color: '#1e293b', marginBottom: '1.5rem' }}>
              Schema Validation Results
            </h2>
            
            <div style={{ display: 'grid', gap: '1rem' }}>
              {validationResults.map((result, idx) => (
                <div key={idx} style={{
                  background: result.isValid ? '#f0fdf4' : '#fef2f2',
                  border: `2px solid ${result.isValid ? '#86efac' : '#fca5a5'}`,
                  borderRadius: '10px',
                  padding: '1.25rem',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flex: 1 }}>
                    {result.isValid ? (
                      <CheckCircle size={24} color="#10b981" />
                    ) : (
                      <AlertCircle size={24} color="#ef4444" />
                    )}
                    <div>
                      <div style={{ fontWeight: '600', color: '#1e293b', marginBottom: '0.25rem' }}>
                        {result.name}
                      </div>
                      <div style={{ fontSize: '0.875rem', color: result.isValid ? '#059669' : '#dc2626' }}>
                        {result.message}
                      </div>
                    </div>
                  </div>
                  <div style={{ 
                    fontSize: '0.75rem', 
                    color: '#64748b',
                    background: 'white',
                    padding: '0.5rem 0.75rem',
                    borderRadius: '6px',
                    border: '1px solid #e2e8f0'
                  }}>
                    {result.headers.length} columns
                  </div>
                </div>
              ))}
            </div>

            {validationResults.every(r => r.isValid) && (
              <button
                onClick={() => {
                  setCurrentStep('merge');
                }}
                style={{
                  marginTop: '1.5rem',
                  padding: '0.875rem 2rem',
                  background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                  color: 'white',
                  border: 'none',
                  borderRadius: '10px',
                  fontSize: '0.9375rem',
                  fontWeight: '600',
                  cursor: 'pointer',
                  transition: 'all 0.3s',
                  width: '100%'
                }}
                onMouseOver={(e) => e.target.style.transform = 'translateY(-2px)'}
                onMouseOut={(e) => e.target.style.transform = 'translateY(0)'}
              >
                Continue to Merge →
              </button>
            )}
          </div>
        )}

        {/* Merge Confirmation Section */}
        {currentStep === 'merge' && (
          <div style={{
            background: 'white',
            borderRadius: '16px',
            padding: '2rem',
            boxShadow: '0 10px 40px rgba(102, 126, 234, 0.15)'
          }}>
            <h2 style={{ fontSize: '1.5rem', fontWeight: '700', color: '#1e293b', marginBottom: '1rem' }}>
              Ready to Merge Patient Data
            </h2>
            <p style={{ color: '#64748b', marginBottom: '2rem' }}>
              All schemas validated successfully. Click below to perform patient-centric merge.
            </p>

            {/* Merge Preview */}
            <div style={{
              background: '#f8fafc',
              border: '2px solid #e2e8f0',
              borderRadius: '12px',
              padding: '1.5rem',
              marginBottom: '2rem'
            }}>
              <h3 style={{ fontSize: '1.125rem', fontWeight: '600', color: '#1e293b', marginBottom: '1rem' }}>
                Merge Preview
              </h3>
              <div style={{ display: 'grid', gap: '0.75rem' }}>
                {validationResults.map((result, idx) => (
                  <div key={idx} style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '0.75rem',
                    background: 'white',
                    borderRadius: '8px',
                    border: '1px solid #e2e8f0'
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                      <FileText size={18} color="#667eea" />
                      <span style={{ fontWeight: '600', color: '#1e293b', fontSize: '0.875rem' }}>
                        {result.name}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.8125rem', color: '#059669', fontWeight: '500' }}>
                      {result.message.includes('via') 
                        ? result.message.match(/linking via '([^']+)'/)?.[1] || 'Ready'
                        : result.message.match(/using '([^']+)'/)?.[1] || 'Ready'
                      }
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div style={{
              background: '#eff6ff',
              border: '2px solid #93c5fd',
              borderRadius: '10px',
              padding: '1rem',
              marginBottom: '2rem',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '0.75rem'
            }}>
              <Activity size={20} color="#3b82f6" style={{ marginTop: '2px', flexShrink: 0 }} />
              <div style={{ fontSize: '0.875rem', color: '#1e40af' }}>
                <strong>How merge works:</strong> The app will create a unified record for each patient,
                linking all their claims, medications, encounters, procedures, allergies, immunizations,
                and other health records based on the validated columns.
              </div>
            </div>

            <button
              onClick={(e) => {
                console.log('BUTTON CLICKED!', e);
                alert('Button clicked! Starting merge...');
                performMerge();
              }}
              disabled={isMerging}
              style={{
                padding: '1rem 2rem',
                background: isMerging 
                  ? 'linear-gradient(135deg, #94a3b8 0%, #64748b 100%)'
                  : 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                color: 'white',
                border: 'none',
                borderRadius: '10px',
                fontSize: '1rem',
                fontWeight: '600',
                cursor: isMerging ? 'not-allowed' : 'pointer',
                transition: 'all 0.3s',
                width: '100%',
                boxShadow: '0 4px 15px rgba(102, 126, 234, 0.4)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '0.5rem',
                opacity: isMerging ? 0.7 : 1,
                pointerEvents: isMerging ? 'none' : 'auto'
              }}
              onMouseOver={(e) => {
                if (!isMerging) {
                  e.target.style.transform = 'translateY(-2px)';
                  e.target.style.boxShadow = '0 6px 20px rgba(102, 126, 234, 0.5)';
                }
              }}
              onMouseOut={(e) => {
                if (!isMerging) {
                  e.target.style.transform = 'translateY(0)';
                  e.target.style.boxShadow = '0 4px 15px rgba(102, 126, 234, 0.4)';
                }
              }}
            >
              {isMerging ? (
                <>
                  <div style={{
                    width: '20px',
                    height: '20px',
                    border: '3px solid rgba(255, 255, 255, 0.3)',
                    borderTop: '3px solid white',
                    borderRadius: '50%',
                    animation: 'spin 1s linear infinite'
                  }} />
                  Merging Data...
                  <style>{`
                    @keyframes spin {
                      0% { transform: rotate(0deg); }
                      100% { transform: rotate(360deg); }
                    }
                  `}</style>
                </>
              ) : (
                '🚀 Perform Patient-Centric Merge'
              )}
            </button>
          </div>
        )}

        {/* Dashboard Section */}
        {currentStep === 'dashboard' && !mergedData && (
          <div style={{
            background: 'white',
            borderRadius: '16px',
            padding: '2rem',
            boxShadow: '0 10px 40px rgba(102, 126, 234, 0.15)',
            textAlign: 'center'
          }}>
            <AlertCircle size={48} color="#ef4444" style={{ margin: '0 auto 1rem' }} />
            <h2 style={{ fontSize: '1.5rem', fontWeight: '700', color: '#1e293b', marginBottom: '0.5rem' }}>
              No Merged Data Available
            </h2>
            <p style={{ color: '#64748b', marginBottom: '1rem' }}>
              The merge process completed but no data was found. This might indicate an issue with the file format or column matching.
            </p>
            <button
              onClick={() => {
                console.log('Resetting app...');
                resetApp();
              }}
              style={{
                padding: '0.75rem 1.5rem',
                background: '#667eea',
                color: 'white',
                border: 'none',
                borderRadius: '8px',
                fontSize: '0.875rem',
                fontWeight: '600',
                cursor: 'pointer'
              }}
            >
              Start Over
            </button>
          </div>
        )}

        {currentStep === 'dashboard' && mergedData && (
          <div>
            {console.log('RENDERING DASHBOARD - mergedData:', mergedData)}
            {console.log('Patients count:', mergedData.patients?.length)}
            
            {/* Merge Info Banner */}
            {mergedData.linkingInfo && (
              <div style={{
                background: 'white',
                borderRadius: '12px',
                padding: '1.25rem',
                marginBottom: '1.5rem',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)',
                border: '2px solid #10b981',
                display: 'flex',
                alignItems: 'center',
                gap: '1rem'
              }}>
                <CheckCircle size={24} color="#10b981" />
                <div>
                  <div style={{ fontWeight: '600', color: '#1e293b', marginBottom: '0.25rem' }}>
                    Merge Completed Successfully
                  </div>
                  <div style={{ fontSize: '0.875rem', color: '#64748b' }}>
                    Patient identifier: <strong>{mergedData.linkingInfo.patientIdColumn}</strong> • 
                    Total patients merged: <strong>{mergedData.linkingInfo.totalPatients}</strong>
                  </div>
                </div>
              </div>
            )}

            {/* Summary Stats */}
            <div style={{ 
              display: 'grid', 
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              gap: '1rem',
              marginBottom: '2rem'
            }}>
              <div style={{
                background: 'white',
                borderRadius: '12px',
                padding: '1.5rem',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)',
                borderLeft: '4px solid #667eea'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <div>
                    <div style={{ fontSize: '0.75rem', color: '#64748b', fontWeight: '600', textTransform: 'uppercase', marginBottom: '0.5rem' }}>
                      Total Patients
                    </div>
                    <div style={{ fontSize: '2rem', fontWeight: '700', color: '#1e293b' }}>
                      {mergedData.patients.length}
                    </div>
                  </div>
                  <Users size={32} color="#667eea" />
                </div>
              </div>

              <div style={{
                background: 'white',
                borderRadius: '12px',
                padding: '1.5rem',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)',
                borderLeft: '4px solid #10b981'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <div>
                    <div style={{ fontSize: '0.75rem', color: '#64748b', fontWeight: '600', textTransform: 'uppercase', marginBottom: '0.5rem' }}>
                      Data Sources
                    </div>
                    <div style={{ fontSize: '2rem', fontWeight: '700', color: '#1e293b' }}>
                      {uploadedFiles.length}
                    </div>
                  </div>
                  <FileText size={32} color="#10b981" />
                </div>
              </div>

              <div style={{
                background: 'white',
                borderRadius: '12px',
                padding: '1.5rem',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)',
                borderLeft: '4px solid #f59e0b'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <div>
                    <div style={{ fontSize: '0.75rem', color: '#64748b', fontWeight: '600', textTransform: 'uppercase', marginBottom: '0.5rem' }}>
                      Total Records
                    </div>
                    <div style={{ fontSize: '2rem', fontWeight: '700', color: '#1e293b' }}>
                      {mergedData.patients.reduce((sum, p) => 
                        sum + p.claims.length + p.medications.length + p.encounters.length + 
                        p.procedures.length + p.allergies.length + p.immunizations.length, 0
                      )}
                    </div>
                  </div>
                  <Database size={32} color="#f59e0b" />
                </div>
              </div>
            </div>

            {/* Export Buttons */}
            <div style={{
              background: 'white',
              borderRadius: '12px',
              padding: '1.5rem',
              marginBottom: '2rem',
              boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)',
              display: 'flex',
              gap: '1rem',
              flexWrap: 'wrap'
            }}>
              <button
                onClick={exportToJSON}
                style={{
                  padding: '0.75rem 1.5rem',
                  background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                  color: 'white',
                  border: 'none',
                  borderRadius: '8px',
                  fontSize: '0.875rem',
                  fontWeight: '600',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                  transition: 'all 0.2s'
                }}
                onMouseOver={(e) => e.target.style.transform = 'translateY(-2px)'}
                onMouseOut={(e) => e.target.style.transform = 'translateY(0)'}
              >
                <Download size={18} />
                Export JSON
              </button>
              
              <button
                onClick={exportToCSV}
                style={{
                  padding: '0.75rem 1.5rem',
                  background: '#10b981',
                  color: 'white',
                  border: 'none',
                  borderRadius: '8px',
                  fontSize: '0.875rem',
                  fontWeight: '600',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                  transition: 'all 0.2s'
                }}
                onMouseOver={(e) => e.target.style.transform = 'translateY(-2px)'}
                onMouseOut={(e) => e.target.style.transform = 'translateY(0)'}
              >
                <Download size={18} />
                Export CSV Summary
              </button>
            </div>

            {/* Patient Records */}
            <div style={{
              background: 'white',
              borderRadius: '12px',
              padding: '2rem',
              boxShadow: '0 2px 8px rgba(0, 0, 0, 0.08)'
            }}>
              <h2 style={{ fontSize: '1.5rem', fontWeight: '700', color: '#1e293b', marginBottom: '1.5rem' }}>
                Patient Records
              </h2>
              
              <div style={{ display: 'grid', gap: '1rem' }}>
                {mergedData.patients.map((patient) => {
                  const isExpanded = expandedPatients.has(patient.Id);
                  const domainTypes = [
                    { key: 'claims', label: 'Claims' },
                    { key: 'medications', label: 'Medications' },
                    { key: 'encounters', label: 'Encounters' },
                    { key: 'procedures', label: 'Procedures' },
                    { key: 'allergies', label: 'Allergies' },
                    { key: 'immunizations', label: 'Immunizations' },
                    { key: 'devices', label: 'Devices' },
                    { key: 'carePlans', label: 'Care Plans' },
                    { key: 'conditions', label: 'Conditions' },
                    { key: 'observations', label: 'Observations' }
                  ].filter(dt => patient[dt.key] && patient[dt.key].length > 0);

                  return (
                    <div key={patient.Id} style={{
                      border: '2px solid #e2e8f0',
                      borderRadius: '10px',
                      overflow: 'hidden',
                      transition: 'all 0.3s'
                    }}>
                      {/* Patient Header */}
                      <div
                        onClick={() => togglePatient(patient.Id)}
                        style={{
                          background: 'linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%)',
                          padding: '1.25rem',
                          cursor: 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          transition: 'all 0.2s'
                        }}
                        onMouseOver={(e) => e.currentTarget.style.background = 'linear-gradient(135deg, #f1f5f9 0%, #e2e8f0 100%)'}
                        onMouseOut={(e) => e.currentTarget.style.background = 'linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%)'}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flex: 1 }}>
                          <div style={{
                            width: '48px',
                            height: '48px',
                            borderRadius: '50%',
                            background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            color: 'white',
                            fontWeight: '700',
                            fontSize: '1.25rem'
                          }}>
                            {(patient.FIRST?.[0] || 'P')}{(patient.LAST?.[0] || 'T')}
                          </div>
                          
                          <div style={{ flex: 1 }}>
                            <div style={{ fontWeight: '700', color: '#1e293b', fontSize: '1.125rem', marginBottom: '0.25rem' }}>
                              {patient.FIRST} {patient.LAST}
                            </div>
                            <div style={{ fontSize: '0.875rem', color: '#64748b' }}>
                              ID: {patient.Id} • {patient.GENDER} • Born: {patient.BIRTHDATE}
                            </div>
                          </div>

                          <div style={{ 
                            display: 'flex', 
                            gap: '0.5rem',
                            flexWrap: 'wrap',
                            maxWidth: '400px'
                          }}>
                            {domainTypes.slice(0, 4).map(dt => {
                              const Icon = getDomainIcon(dt.key);
                              return (
                                <div key={dt.key} style={{
                                  background: 'white',
                                  border: '1px solid #e2e8f0',
                                  borderRadius: '6px',
                                  padding: '0.375rem 0.75rem',
                                  fontSize: '0.75rem',
                                  fontWeight: '600',
                                  color: '#475569',
                                  display: 'flex',
                                  alignItems: 'center',
                                  gap: '0.375rem'
                                }}>
                                  <Icon size={14} />
                                  {patient[dt.key].length}
                                </div>
                              );
                            })}
                            {domainTypes.length > 4 && (
                              <div style={{
                                background: 'white',
                                border: '1px solid #e2e8f0',
                                borderRadius: '6px',
                                padding: '0.375rem 0.75rem',
                                fontSize: '0.75rem',
                                fontWeight: '600',
                                color: '#475569'
                              }}>
                                +{domainTypes.length - 4} more
                              </div>
                            )}
                          </div>
                        </div>

                        <div>
                          {isExpanded ? (
                            <ChevronDown size={24} color="#667eea" />
                          ) : (
                            <ChevronRight size={24} color="#94a3b8" />
                          )}
                        </div>
                      </div>

                      {/* Patient Details */}
                      {isExpanded && (
                        <div style={{ padding: '1.5rem', background: 'white' }}>
                          {domainTypes.map(dt => {
                            const Icon = getDomainIcon(dt.key);
                            return (
                              <div key={dt.key} style={{ marginBottom: '1.5rem' }}>
                                <div style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  gap: '0.75rem',
                                  marginBottom: '0.75rem',
                                  paddingBottom: '0.75rem',
                                  borderBottom: '2px solid #f1f5f9'
                                }}>
                                  <Icon size={20} color="#667eea" />
                                  <h4 style={{ 
                                    margin: 0, 
                                    fontSize: '1rem', 
                                    fontWeight: '600',
                                    color: '#1e293b'
                                  }}>
                                    {dt.label} ({patient[dt.key].length})
                                  </h4>
                                </div>
                                
                                <div style={{ 
                                  display: 'grid',
                                  gap: '0.75rem',
                                  maxHeight: '300px',
                                  overflowY: 'auto',
                                  padding: '0.5rem'
                                }}>
                                  {patient[dt.key].slice(0, 10).map((record, idx) => (
                                    <div key={idx} style={{
                                      background: '#f8fafc',
                                      border: '1px solid #e2e8f0',
                                      borderRadius: '6px',
                                      padding: '0.75rem',
                                      fontSize: '0.8125rem'
                                    }}>
                                      {Object.entries(record).slice(0, 5).map(([key, value]) => (
                                        <div key={key} style={{ 
                                          display: 'flex',
                                          marginBottom: '0.25rem'
                                        }}>
                                          <span style={{ 
                                            fontWeight: '600',
                                            color: '#64748b',
                                            minWidth: '120px'
                                          }}>
                                            {key}:
                                          </span>
                                          <span style={{ color: '#1e293b' }}>
                                            {value || 'N/A'}
                                          </span>
                                        </div>
                                      ))}
                                    </div>
                                  ))}
                                  {patient[dt.key].length > 10 && (
                                    <div style={{
                                      textAlign: 'center',
                                      color: '#64748b',
                                      fontSize: '0.875rem',
                                      fontStyle: 'italic',
                                      padding: '0.5rem'
                                    }}>
                                      ... and {patient[dt.key].length - 10} more records
                                    </div>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
};

export default HealthcareDataIntegration;
