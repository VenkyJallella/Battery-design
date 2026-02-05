import streamlit as st
import pandas as pd
import json
from google.cloud import storage
from datetime import datetime
import io

# --- Configuration ---
BUCKET_NAME = "thermal-battery-archive"

def parse_design_data(uploaded_file):
    """
    Parses the specific 'Matrix' format of the Thermal Battery Design sheet.
    Rotates (transposes) data so Designs are rows and Parameters are columns.
    """
    # Load raw data without header to handle the custom structure
    # Using openpyxl engine for xlsx files
    df_raw = pd.read_excel(uploaded_file, header=None, engine='openpyxl')

    # Identify Key Rows based on your file structure
    # Row index 4 contains "Battery Code" label in Col 1
    # Data values start from Column index 3 (Column D)
    
    # 1. Extract Parameter Names (Column B, index 1) and Units (Column C, index 2)
    # We slice from row 4 to the end to capture all parameters
    param_names = df_raw.iloc[4:, 1].values
    units = df_raw.iloc[4:, 2].fillna('').astype(str).values
    
    # Construct distinct column headers: "Parameter Name (Unit)"
    headers = []
    for name, unit in zip(param_names, units):
        clean_name = str(name).strip()
        clean_unit = str(unit).strip()
        if clean_unit and clean_unit.lower() != 'nan':
            headers.append(f"{clean_name} ({clean_unit})")
        else:
            headers.append(clean_name)

    # 2. Extract Data Values (Column D onwards, Row 4 onwards)
    data_values = df_raw.iloc[4:, 3:]
    
    # 3. Transpose: Convert Columns (Designs) to Rows
    df_transposed = data_values.transpose()
    
    # 4. Assign Headers
    df_transposed.columns = headers
    
    # 5. Clean up: Reset index and ensure correct data types
    # We filter out rows that are completely empty (if any)
    df_transposed = df_transposed.dropna(how='all')
    
    return df_transposed

def upload_to_gcs(dataframe, bucket_name):
    """
    Uploads the dataframe as a JSON file to the specified Google Cloud Storage bucket.
    Uses 'Battery Code' to organize the file.
    """
    try:
        # Create a GCS Client (Automatically uses Vertex AI / Cloud credentials)
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)

        # 1. Determine Identity (Battery Code) for file naming
        # Check if 'Battery Code' exists in the columns
        battery_code = "UNKNOWN"
        # Look for a column that likely contains 'Battery Code'
        possible_cols = [c for c in dataframe.columns if "Battery Code" in c]
        if possible_cols:
            # Take the first value from the first row as the identifier
            val = dataframe[possible_cols[0]].iloc[0]
            if pd.notna(val):
                battery_code = str(val)

        # 2. Convert Data to JSON
        json_data = dataframe.to_json(orient='records', indent=4)
        
        # 3. Define Filename: battery_code/design_data_TIMESTAMP.json
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        blob_name = f"{battery_code}/design_data_{timestamp}.json"
        
        # 4. Upload
        blob = bucket.blob(blob_name)
        blob.upload_from_string(json_data, content_type='application/json')
        
        return True, blob_name
        
    except Exception as e:
        return False, str(e)

# --- UI Layout (Streamlit) ---
st.set_page_config(page_title="Thermal Battery Excel Adaptor", layout="wide")

st.title("🔋 Thermal Battery Design - Excel Adaptor")
st.markdown("Upload the Design Data Excel Sheet to convert, review, and archive.")

# 1. File Uploader
uploaded_file = st.file_uploader("Choose an Excel file", type=['xlsx', 'xls'])

if uploaded_file is not None:
    try:
        # Parse Data
        df = parse_design_data(uploaded_file)
        
        st.divider()
        st.subheader("Human Review & Correction")
        
        # Initialize session state for Edit Mode
        if 'edit_mode' not in st.session_state:
            st.session_state.edit_mode = False

        # "EDIT" Button Logic
        col_actions_1, col_actions_2 = st.columns([1, 10])
        with col_actions_1:
            if st.button("✏️ EDIT"):
                st.session_state.edit_mode = True
        
        # Display Data (Editable or Static based on state)
        if st.session_state.edit_mode:
            st.info("Edit Mode Enabled. Click on any cell to modify values.")
            edited_df = st.data_editor(df, num_rows="dynamic", use_container_width=True)
        else:
            st.write("View Mode (Press EDIT to make changes)")
            st.dataframe(df, use_container_width=True)
            edited_df = df  # In view mode, edited_df is just the original df

        st.divider()

        # "UPLOAD" Button Logic
        if st.button("☁️ UPLOAD to Archive"):
            with st.spinner("Uploading to Thermal Battery Archive..."):
                success, message = upload_to_gcs(edited_df, BUCKET_NAME)
                
                if success:
                    st.success(f"✅ Data successfully uploaded!")
                    st.code(f"gs://{BUCKET_NAME}/{message}", language="bash")
                else:
                    st.error(f"❌ Upload Failed: {message}")

    except Exception as e:
        st.error(f"Error parsing file: {e}")